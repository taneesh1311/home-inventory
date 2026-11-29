"""The user guide: Markdown pages in catalog/help/, shown in the app at /help/ and readable on GitHub.

Only a small, safe subset of Markdown is supported (headings, paragraphs, lists, bold, italics, code,
links, notes). Everything is HTML-escaped first, so a page can never inject markup.
"""
import html
import re
from functools import lru_cache
from pathlib import Path

FOLDER = Path(__file__).resolve().parent / "help"
# Reading order for the index; any other page is listed after these.
ORDER = ["getting-started", "items", "documents", "labels-and-scanning", "warranty-and-service",
         "dashboard-and-search", "people-and-access", "phones", "away-from-home", "branding",
         "backups", "troubleshooting"]
SLUG = re.compile(r"^[a-z0-9-]+$")


def _inline(text):
    text = html.escape(text, quote=True)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*([^*\s][^*]*)\*(?!\w)", r"<em>\1</em>", text)

    def link(match):
        label, target = match.group(1), html.unescape(match.group(2))
        if target.endswith(".md") and SLUG.match(target[:-3]):   # another guide page
            target = f"/help/{target[:-3]}/"
        elif not re.match(r"^(/(?!/)|https://|#)", target):      # nothing else (no javascript:, no //host)
            return label
        return f'<a href="{html.escape(target, quote=True)}">{label}</a>'
    return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, text)


def render(source):
    """Markdown subset -> (title, html)."""
    out, para, items, kind, title = [], [], [], None, ""

    def flush():
        nonlocal para, items, kind
        if para:
            out.append("<p>" + _inline(" ".join(para)) + "</p>")
        if items:
            out.append(f"<{kind}>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + f"</{kind}>")
        para, items, kind = [], [], None

    for raw in source.splitlines():
        line = raw.rstrip()
        bullet = re.match(r"^\s*[-*] (.*)", line)
        number = re.match(r"^\s*\d+\. (.*)", line)
        heading = re.match(r"^(#{1,3}) (.*)", line)
        if not line.strip():
            flush()
        elif heading:
            flush()
            level = len(heading.group(1))
            if level == 1 and not title:
                title = heading.group(2).strip()
                continue
            text = heading.group(2).strip()
            anchor = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
            out.append(f'<h{level} id="{anchor}">{_inline(text)}</h{level}>')
        elif line.startswith("> "):
            flush()
            out.append('<p class="help-note">' + _inline(line[2:]) + "</p>")
        elif bullet or number:
            want = "ul" if bullet else "ol"
            if para or (kind and kind != want):
                flush()
            kind = want
            items.append((bullet or number).group(1))
        elif items and raw.startswith("  "):
            items[-1] += " " + line.strip()      # a wrapped list item
        else:
            if items:
                flush()
            para.append(line.strip())
    flush()
    return title, "\n".join(out)


@lru_cache(maxsize=None)
def pages():
    """[(slug, title, summary)] in reading order."""
    found = {}
    for path in FOLDER.glob("*.md"):
        text = path.read_text(encoding="utf-8")
        title, _ = render(text)
        summary = next((l.strip() for l in text.splitlines()[1:] if l.strip() and not l.startswith(("#", ">", "-"))), "")
        found[path.stem] = (path.stem, title or path.stem, summary)
    ordered = [found.pop(s) for s in ORDER if s in found]
    return ordered + sorted(found.values())


@lru_cache(maxsize=None)
def page(slug):
    if not SLUG.match(slug or ""):
        return None
    path = FOLDER / f"{slug}.md"
    if not path.is_file():
        return None
    return render(path.read_text(encoding="utf-8"))
