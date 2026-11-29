"""Local receipt intake. All paths returned by this module are relative to the supplied data root."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

try:
    from pillow_heif import register_heif_opener
except ImportError:
    pass
else:
    register_heif_opener()


MAX_FILES = 24
MAX_BYTES = 24 * 1024 * 1024
MAX_BATCH_BYTES = 64 * 1024 * 1024
MAX_PIXELS = 48_500_000
MAX_EXTRACTION_PAGES = 24
MAX_SECONDS = 150
MAX_TEXT = 220_000
FORMATS = {"JPEG": ("jpg", "image/jpeg"), "PNG": ("png", "image/png"), "HEIF": ("heic", "image/heic")}


class IntakeError(ValueError):
    """The upload cannot be accepted; safe to display to the owner."""


def _identify(path):
    with path.open("rb") as stream:
        if stream.read(5) == b"%PDF-":
            stream.seek(max(0, path.stat().st_size - 4096))
            if b"%%EOF" not in stream.read():
                raise IntakeError("This PDF appears incomplete. Please upload the original again.")
            return "pdf", "application/pdf"
    try:
        with Image.open(path) as image:
            if image.format not in FORMATS:
                raise IntakeError("Choose a PDF, JPEG, PNG or supported HEIC image.")
            if image.width * image.height > MAX_PIXELS:
                raise IntakeError("This photo is too large. Choose an image of up to 48 megapixels.")
            kind = FORMATS[image.format]
            image.verify()
            return kind
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise IntakeError("The file could not be read. Try a PDF, JPEG or PNG.") from exc


def _folder(kind):
    """Folder names inside the data folder: originals/previews on the NAS, Documents/Thumbnails on Windows."""
    from django.conf import settings
    return getattr(settings, "INVENTORY_FOLDERS", {}).get(kind, kind)


def store_uploads(uploads, root, *, images_only=False):
    """Stage and validate all parts, then publish immutable original bytes atomically.

    Return (order-sensitive batch SHA256, ordered list of page metadata). One PDF
    can contain multiple pages. Camera photos are separate originals, in input order.
    """
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    uploads = list(uploads)
    if not 1 <= len(uploads) <= MAX_FILES:
        raise IntakeError(f"Choose between 1 and {MAX_FILES} files.")
    pages = []
    batch_bytes = 0
    with tempfile.TemporaryDirectory(dir=root, prefix=".intake-") as stage:
        for i, upload in enumerate(uploads):
            staged = Path(stage, str(i))
            sha = hashlib.sha256()
            size = 0
            upload.seek(0)
            with staged.open("wb") as target:
                for chunk in iter(lambda: upload.read(256 * 1024), b""):
                    size += len(chunk)
                    batch_bytes += len(chunk)
                    if size > MAX_BYTES or batch_bytes > MAX_BATCH_BYTES:
                        raise IntakeError("Uploads are limited to 24 MiB per file and 64 MiB per document.")
                    sha.update(chunk)
                    target.write(chunk)
            ext, mime = _identify(staged)
            if images_only and mime == "application/pdf":
                raise IntakeError("Choose a JPEG, PNG or HEIC photo.")
            digest = sha.hexdigest()
            filename = Path(str(getattr(upload, "name", "")).replace("\\", "/")).name
            filename = re.sub(r"[\x00-\x1f\x7f]", "", filename)[:180] or f"Page-{i+1}.{ext}"
            relative = Path(_folder("originals"), digest[:2], digest + "." + ext)
            pages.append({"path": relative.as_posix(), "name": filename, "sha256": digest,
                          "mime": mime, "size": size})
        for i, page in enumerate(pages):
            target = root / page["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                os.replace(Path(stage, str(i)), target)
    return _batch_digest(pages), pages


def _batch_digest(pages):
    return hashlib.sha256(b"".join(bytes.fromhex(page["sha256"]) for page in pages)).hexdigest()


def _limits():
    import resource

    for resource_type, limit in [(resource.RLIMIT_AS, 850 * 1024 * 1024),
                                 (resource.RLIMIT_FSIZE, 40 * 1024 * 1024)]:
        _, hard = resource.getrlimit(resource_type)
        ceiling = limit if hard == resource.RLIM_INFINITY else min(limit, hard)
        resource.setrlimit(resource_type, (ceiling, ceiling))


def _run(command, work, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("Processing time limit reached.")
    # OCR runs in the single-threaded worker. Files bound output size and avoid pipe buffering.
    with tempfile.TemporaryFile(dir=work) as output:
        subprocess.run(command, cwd=work, stdin=subprocess.DEVNULL, stdout=output,
                       stderr=subprocess.DEVNULL, timeout=min(35, remaining), check=True,
                       env={**os.environ, "OMP_THREAD_LIMIT": "1"},
                       preexec_fn=_limits if sys.platform.startswith("linux") else None,
                       # The Windows app has no console; don't flash one for each OCR or PDF step.
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        output.seek(0)
        return output.read(MAX_TEXT * 4).decode("utf-8", errors="replace")[:MAX_TEXT]


def _pdf_info_and_text(pdf, work, deadline):
    """Use Poppler on the NAS; isolated pypdf also supports a local desktop without Poppler tools."""
    if shutil.which("pdftotext") and shutil.which("pdfinfo"):
        info = _run(["pdfinfo", str(pdf)], work, deadline)
        count = int(re.search(r"^Pages:\s*(\d+)", info, re.M)[1])
        text = _run(["pdftotext", "-layout", "-enc", "UTF-8", "-f", "1", "-l",
                     str(MAX_EXTRACTION_PAGES), str(pdf), "-"], work, deadline)
        pages = text.split("\f")
        return count, pages[:count]
    script = ("from pypdf import PdfReader;import sys,json;"
              "r=PdfReader(sys.argv[1]);n=len(r.pages);"
              "print(json.dumps([n,[(r.pages[i].extract_text(extraction_mode='layout') or '')"
              "[:7000] for i in range(min(n,24))]],ensure_ascii=False))")
    return json.loads(_run([sys.executable, "-X", "utf8", "-c", script, str(pdf)], work, deadline))


def _render_pdf(pdf, index, work, deadline):
    prefix = work / "rendered"
    if shutil.which("pdftoppm"):
        _run(["pdftoppm", "-f", str(index+1), "-l", str(index+1), "-singlefile",
              "-scale-to", "2200", "-png", str(pdf), str(prefix)], work, deadline)
        return prefix.with_suffix(".png")
    # Windows app without Poppler: pdfium (pip wheel) renders the page, in its own process like pypdf.
    script = ("import pypdfium2 as p,sys;d=p.PdfDocument(sys.argv[1]);pg=d[int(sys.argv[2])];"
              "w,h=pg.get_size();pg.render(scale=min(4,2200/max(w,h))).to_pil().save(sys.argv[3]);print('ok')")
    target = prefix.with_suffix(".png")
    _run([sys.executable, "-X", "utf8", "-c", script, str(pdf), str(index), str(target)], work, deadline)
    return target


def _prepare_photo(path, work):
    with Image.open(path) as photo:
        if photo.width * photo.height > MAX_PIXELS:
            raise ValueError("Image exceeds dimension limit.")
        photo.draft("RGB", (2400, 2400))
        photo.thumbnail((2400, 2400))
        image = ImageOps.exif_transpose(photo).convert("RGBA")
    canvas = Image.new("RGB", image.size, "white")
    canvas.paste(image, mask=image.getchannel("A"))
    output = work / "prepared.png"
    canvas.save(output)
    return output


def _preview(path, root, digest, work):
    relative = Path(_folder("previews"), digest[:2], digest + ".png")
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(path) as image:
        image.thumbnail((900, 1100))
        image.convert("RGB").save(work / "preview.png")
    os.replace(work / "preview.png", target)
    return relative.as_posix()


def extract_document(pages, root):
    """Return {text, preview, warnings, suggestions} without modifying originals.

    Warnings are owner-facing. Failed or exhausted OCR still yields a reviewable
    document. The first page is previewed and page ordering is preserved.
    """
    root = Path(root).resolve()
    deadline = time.monotonic() + MAX_SECONDS
    texts, warnings = [], []
    preview = ""
    digest = _batch_digest(pages)
    page_number = 0
    with tempfile.TemporaryDirectory(dir=root, prefix=".extract-") as temp:
        work = Path(temp)
        for part in pages:
            source = (root / part["path"]).resolve()
            if not source.is_relative_to(root / _folder("originals")):
                raise ValueError("Invalid original path.")
            pdf = part["mime"] == "application/pdf"
            try:
                count, embedded = _pdf_info_and_text(source, work, deadline) if pdf else (1, [""])
            except (OSError, ValueError, TypeError, IndexError, subprocess.SubprocessError):
                warnings.append("A PDF could not be opened for extraction. Its original is available.")
                continue
            for idx in range(count):
                page_number += 1
                if page_number > MAX_EXTRACTION_PAGES or time.monotonic() >= deadline:
                    warnings.append("Automatic reading reached its page or time limit.")
                    break
                content = embedded[idx].strip() if idx < len(embedded) else ""
                need_ocr = len(re.sub(r"\W", "", content)) < 15
                try:
                    if need_ocr or page_number == 1:
                        rendered = _render_pdf(source, idx, work, deadline) if pdf else _prepare_photo(source, work)
                        if page_number == 1:
                            preview = _preview(rendered, root, digest, work)
                        if need_ocr:
                            read = _run(["tesseract", str(rendered), "stdout", "-l", "eng"],
                                        work, deadline).strip()
                            content = read or content
                except (OSError, ValueError, subprocess.SubprocessError, Image.DecompressionBombError):
                    warnings.append(f"Page {page_number} could only be partially processed. Check the original.")
                texts.append(content)
            if page_number > MAX_EXTRACTION_PAGES or time.monotonic() >= deadline:
                break
    text = "\n\n".join(texts)[:MAX_TEXT]
    if not text.strip():
        warnings.append("No readable text found. Enter purchase details manually.")
    return {"text": text, "preview": preview, "warnings": list(dict.fromkeys(warnings)),
            "suggestions": suggest_purchase(text)}


MONEY = r"(?:[£$€]\s*)?(\d{1,9}(?:,\d{3})*\.\d{2})"
ENDING_PRICE = re.compile(r"\s+" + MONEY + r"\s*$")
QUANTITY = re.compile(r"^(?P<name>.+?)\s+(?:(?:qty\s*[:=]?\s*)?(?P<qty>\d{1,3})\s*(?:x|×|@)\s*)" + MONEY + r"$", re.I)
SUMMARY = re.compile(r"\b(?:sub\s*total|total|vat|change|paid|payment|discount|tax|delivery|shipping|balance)\b", re.I)


def _date(text):
    # Prefer explicitly labelled issue/purchase dates, avoiding warranty/due dates.
    rows = [v for v in text.splitlines() if not re.search(r"\b(due|expiry|expiration)\b", v, re.I)]
    rows.sort(key=lambda row: not bool(re.search(r"\b(date|issued|purchased)\b", row, re.I)))
    for row in rows[:120]:
        for candidate in re.findall(r"\b(?:\d{4}-\d\d?-\d\d?|\d\d?[./-]\d\d?[./-]\d{2,4}|\d\d? [a-zA-Z]{3,9} \d{4})\b", row):
            for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d.%m.%Y", "%d %B %Y", "%d %b %Y"):
                try:
                    return datetime.strptime(candidate, fmt).date().isoformat()
                except ValueError:
                    pass
    return ""


def suggest_purchase(text):
    """Conservative, editable UK-first suggestions. Omit unknown or ambiguous numbers."""
    rows = [line.strip() for line in text[:MAX_TEXT].splitlines() if line.strip()]
    retailer = next((v[:160] for v in rows[:8] if re.search(r"[A-Za-z]{2}", v)
                     and not re.match(r"^(?:tax\s+)?(?:invoice|receipt|date|order|bill to|customer)\b", v, re.I)), "")
    reference = re.search(r"\b(?:invoice|receipt|order)\s*(?:number|no\.?|ref(?:erence)?|#|:)\s*[:#]?\s*([A-Z0-9][A-Z0-9/_-]*)", text, re.I)
    currencies = [code for code, pattern in [("GBP", r"£|\bGBP\b"), ("USD", r"\bUSD\b"), ("EUR", r"€|\bEUR\b")]
                  if re.search(pattern, text, re.I)]
    currency = currencies[0] if len(currencies) == 1 else ""
    lines, total = [], ""
    for row in rows:
        price = ENDING_PRICE.search(row)
        if not price:
            continue
        prefix = row[:price.start()].strip()
        amount = price[1].replace(",", "")
        if re.search(r"^(?:(?:grand|invoice|order|receipt)\s+)?total(?:\s+(?:due|paid|incl\.?\s+VAT))?\s*:?\s*$", prefix, re.I):
            total = amount
            continue
        if SUMMARY.search(prefix) or not re.search(r"[A-Za-z]{2}", prefix):
            continue
        explicit = QUANTITY.match(prefix)
        # Also accept table rows such as "Hard drive    2    45.00    90.00".
        table = re.match(r"^(.+?)\s{2,}(\d{1,3})\s+" + MONEY + r"$", prefix)
        if explicit or table:
            match = explicit or table
            name, qty, unit = match[1].strip(), int(match[2]), match[3].replace(",", "")
            if qty < 1 or Decimal(unit) * qty != Decimal(amount):
                continue
        else:
            lead = re.match(r"^(\d{1,3})\s*[x×]\s+(.+)$", prefix, re.I)
            if lead:
                name, qty = lead[2].strip(), int(lead[1])
                if not qty:
                    continue
                exact = Decimal(amount) / qty
                if exact != exact.quantize(Decimal(".01")):
                    continue
                unit = f"{exact:.2f}"
            else:
                qty, name, unit = 1, prefix, amount
        if len(name) <= 180 and len(lines) < 150:
            lines.append({"name": name, "qty": qty, "unit_price": unit})
    return {"retailer": retailer, "reference": reference[1][:100] if reference else "",
            "date": _date(text), "total": total, "currency": currency, "lines": lines}
