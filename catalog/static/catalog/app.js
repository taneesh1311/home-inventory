if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
/* Inventory: page behaviours. Plain JS, no dependencies. */
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => el.querySelectorAll(s);
  const root = document.documentElement;
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const store = (k, v) => { try { return v === undefined ? localStorage.getItem(k) : localStorage.setItem(k, v); } catch (e) { return null; } };
  const seenKey = 'seen:' + location.pathname;
  let seen = false;
  try { seen = !!sessionStorage.getItem(seenKey); sessionStorage.setItem(seenKey, '1'); } catch (e) {}
  if (seen) root.classList.add('seen');

  /* ---------- Item photo: opens over the page instead of navigating to the file ---------- */
  document.addEventListener('click', e => {
    const link = e.target.closest('.view-photo a, a.doc-photo');
    if (!link || e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0 || !window.HTMLDialogElement) return;
    e.preventDefault();
    const alt = link.querySelector('img')?.alt || 'Photo';
    const box = document.createElement('dialog');
    box.className = 'photo-lightbox';
    box.setAttribute('aria-label', alt);
    box.innerHTML = `<button type="button" class="lightbox-close" aria-label="Close photo">&times;</button><img src="${esc(link.href)}" alt="${esc(alt)}">`;
    box.addEventListener('click', () => box.close());
    box.addEventListener('close', () => { box.remove(); link.focus(); });
    document.body.append(box);
    box.showModal();
    box.querySelector('.lightbox-close').focus();
  });

  /* ---------- Document quick view: the PDF or image opens over the page ---------- */
  document.addEventListener('click', e => {
    const opener = e.target.closest('[data-quickview]');
    if (!opener || !window.HTMLDialogElement || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    const url = opener.dataset.quickview, title = opener.dataset.title || 'Document';
    const isImage = (opener.dataset.mime || '').startsWith('image/');
    const box = document.createElement('dialog');
    box.className = 'doc-viewer';
    box.setAttribute('aria-label', title);
    box.innerHTML = `<div class="doc-viewer-bar"><strong>${esc(title)}</strong><a class="btn secondary" href="${esc(url)}" target="_blank" rel="noopener">Open in new tab</a><button type="button" class="lightbox-close" aria-label="Close quick view">&times;</button></div>` +
      (isImage ? `<img src="${esc(url)}" alt="${esc(title)}">` : `<iframe src="${esc(url)}" title="${esc(title)}"></iframe>`);
    box.addEventListener('click', ev => { if (ev.target === box || ev.target.closest('.lightbox-close')) box.close(); });
    box.addEventListener('close', () => { box.remove(); opener.focus(); });
    document.body.append(box);
    box.showModal();
    box.querySelector('.lightbox-close').focus();
  });

  /* ---------- Back link: returns to the page you came from within the app ---------- */
  const back = $('.back-link');
  let cameFrom = null;
  try { cameFrom = document.referrer && new URL(document.referrer); } catch (e) {}
  // A form you just saved is not somewhere to go back to, so after saving it stays the usual link.
  const fromForm = cameFrom && /\/(edit|new)\/$|\/login\/$/.test(cameFrom.pathname);
  if (back && cameFrom && !fromForm && cameFrom.origin === location.origin && cameFrom.pathname !== location.pathname && history.length > 1) {
    back.textContent = '← Back';
    back.href = cameFrom.href;
    back.addEventListener('click', e => {
      if (e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
      e.preventDefault();
      history.back();
    });
  }

  /* ---------- Photo upload: shows the chosen photo before saving ---------- */
  $$('.photo-field input[type=file]').forEach(input => {
    const img = input.parentElement.querySelector('.upload-preview');
    let url = '';
    input.addEventListener('change', () => {
      if (url) URL.revokeObjectURL(url);
      const file = input.files[0];
      url = file && file.type.startsWith('image/') ? URL.createObjectURL(file) : '';
      img.hidden = !url;
      if (url) img.src = url; else img.removeAttribute('src');
    });
  });

  /* ---------- Forms required by the app (ids are part of the template contract) ---------- */
  $('#add-line')?.addEventListener('click', () => {
    const total = $('#id_form-TOTAL_FORMS');
    if (+total.value >= 150) return;
    $('#lines').insertAdjacentHTML('beforeend', $('#line-template').innerHTML.replaceAll('__prefix__', total.value));
    total.value = +total.value + 1;
  });

  const files = $('#files');
  if (files) {
    let ordered = [];
    const list = $('#filelist'), camera = $('#camera');
    const sync = () => {
      const dt = new DataTransfer();
      ordered.forEach(f => dt.items.add(f));
      files.files = dt.files;
      list.replaceChildren(...ordered.map((f, i) => {
        const li = document.createElement('li');
        li.append(f.name + ' ');
        for (const [name, fn] of [['Up', () => { if (i) [ordered[i - 1], ordered[i]] = [ordered[i], ordered[i - 1]]; }], ['Remove', () => ordered.splice(i, 1)]]) {
          const b = document.createElement('button');
          b.type = 'button'; b.className = 'text'; b.textContent = name;
          b.onclick = () => { fn(); sync(); };
          li.append(b);
        }
        return li;
      }));
    };
    files.onchange = () => { ordered = [...ordered, ...files.files]; sync(); };
    if (camera) camera.onchange = () => { ordered.push(...camera.files); camera.value = ''; sync(); };
  }

  /* ---------- Theme: device setting by default, toggle persists the choice ---------- */
  const theme = document.createElement('button');
  theme.type = 'button'; theme.className = 'theme-toggle';
  theme.innerHTML = '<span class="icon-moon" aria-hidden="true"><svg class="icon" viewBox="0 0 24 24"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg></span><span class="icon-sun" aria-hidden="true"><svg class="icon" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg></span>';
  const currentTheme = () => root.dataset.theme || (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark');
  const applyTheme = t => {
    root.dataset.theme = t;
    $$('meta[name=theme-color]').forEach(m => { m.removeAttribute('media'); m.content = t === 'light' ? '#F4F2EA' : '#171A15'; });
    theme.setAttribute('aria-label', t === 'light' ? 'Switch to dark mode' : 'Switch to light mode');
  };
  if (store('theme')) root.dataset.theme = store('theme');
  theme.onclick = () => {
    const t = currentTheme() === 'light' ? 'dark' : 'light';
    applyTheme(t); store('theme', t);
    theme.classList.remove('wind'); theme.offsetWidth; theme.classList.add('wind');
  };
  const bar = $('.bar-actions');
  bar ? bar.insertBefore(theme, $('.signout', bar)) : document.body.append(theme);
  applyTheme(currentTheme());

  /* ---------- Page heading: eyebrow when there is no back link ---------- */
  const head = $('.house-heading'), h1 = head && $('h1', head);
  if (h1 && !$('.back-link', head)) {
    const e = document.createElement('span');
    e.className = 'eyebrow'; e.textContent = document.documentElement.dataset.house || 'Inventory';
    const tb = h1.closest('.toolbar') || h1;
    tb.before(e);
  }

  /* ---------- Form footers: Cancel/Save sit in the heading row ---------- */
  const footer = $('form .footer'), toolbar = $('.house-heading .toolbar');
  if (footer && toolbar) {
    const form = footer.closest('form');
    if (!form.id) form.id = 'page-form';
    $$('button', footer).forEach(b => b.setAttribute('form', form.id));
    footer.classList.add('heading-actions');
    const preview = $('.item-editor .tag-preview');
    if (preview) { footer.classList.add('preview-actions'); preview.append(footer); } else toolbar.append(footer);
  }

  /* ---------- Rows open their item ---------- */
  document.addEventListener('click', e => {
    const row = e.target.closest('tr[data-href]');
    if (row && !e.target.closest('a,button,input,select')) location.assign(row.dataset.href);
  });

  /* ---------- Split-flap: table cells, KPIs and the item ticket flip into place ---------- */
  const DRUMS = ['0123456789', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'];
  const FLIP = 55, LAND = 170, CHAR_GAP = 18;
  const graphemes = t => window.Intl?.Segmenter ? Array.from(new Intl.Segmenter(undefined, { granularity: 'grapheme' }).segment(t), s => s.segment) : Array.from(t);
  const easeOut = p => 1 - Math.pow(1 - p, 3);
  const settle = p => { const s = 1.70158 * 1.2; p -= 1; return p * p * ((s + 1) * p + s) + 1; };
  const flaps = [];
  let raf = 0;
  function flapLoop(now) {
    for (let w = flaps.length - 1; w >= 0; w--) {
      const job = flaps[w];
      let done = true;
      for (const c of job.cells) {
        if (c.done) continue;
        done = false;
        const t = now - c.start;
        if (t < 0) continue;
        const k = Math.floor(t / FLIP);
        const ch = k < c.flips ? c.drum[(c.idx - c.flips + k + c.drum.length) % c.drum.length] : c.ch;
        if (c.shown !== ch) { c.el.textContent = ch; c.shown = ch; }
        if (k < c.flips) {
          const p = easeOut((t - k * FLIP) / FLIP);
          c.el.style.transform = `translateY(${(p - 1) * .3}em)`;
          c.el.style.opacity = .35 + .65 * p;
        } else {
          const p = Math.min(1, (t - c.flips * FLIP) / LAND);
          c.el.style.transform = p < 1 ? `translateY(${(settle(p) - 1) * .3}em)` : '';
          c.el.style.opacity = '';
          c.done = p >= 1;
        }
      }
      if (done) { job.wrap.replaceWith(job.target); flaps.splice(w, 1); }
    }
    raf = flaps.length ? requestAnimationFrame(flapLoop) : 0;
  }
  function flapAll(list) {
    const widths = list.map(([node]) => { const r = document.createRange(); r.selectNodeContents(node); return r.getBoundingClientRect().width; });
    const t0 = performance.now();
    list.forEach(([node, delay], n) => {
      const target = node.nodeValue, wrap = document.createElement('span'), cells = [];
      wrap.className = 'flap'; wrap.setAttribute('aria-label', target.trim());
      if (widths[n]) wrap.style.width = widths[n] + 'px';
      graphemes(target).forEach((ch, i) => {
        const el = document.createElement('b'), drum = ch.trim() && DRUMS.find(d => d.includes(ch));
        el.setAttribute('aria-hidden', 'true');
        el.textContent = drum ? '\u00a0' : ch;
        wrap.append(el);
        if (drum) { const idx = drum.indexOf(ch); cells.push({ el, ch, drum, idx, flips: 2 + idx % 2, start: t0 + delay + i * CHAR_GAP, shown: null, done: false }); }
      });
      node.replaceWith(wrap);
      flaps.push({ wrap, target, cells });
    });
    if (!raf && flaps.length) raf = requestAnimationFrame(flapLoop);
  }
  const textNodes = el => {
    const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT), out = [];
    for (let n; (n = w.nextNode());) if (n.nodeValue.trim().length > 1) out.push(n);
    return out;
  };
  const flapTargets = () => {
    const list = [];
    $$('.inventory-list .data-table tbody tr').forEach((tr, r) =>
      textNodes(tr).filter(n => !n.parentElement.closest('.main-cell')).forEach((n, c) => list.push([n, Math.min(r, 8) * 35 + c * 40])));
    $$('.kpi strong').forEach((el, i) => textNodes(el).forEach(n => list.push([n, i * 70])));
    return list;
  };

  if (!reduce && $('.inventory-list .data-table tbody tr, .kpi strong')) {
    root.classList.add('flap-pending');
    let started = false;
    const start = () => { if (started) return; started = true; flapAll(flapTargets()); root.classList.remove('flap-pending'); };
    setTimeout(start, 1500); // never leave text hidden if load stalls
    document.readyState === 'complete' ? setTimeout(start, 250) : addEventListener('load', () => setTimeout(start, 250), { once: true });
  }
  $$('.inventory-list tbody tr, .content .row').forEach((el, i) => el.style.setProperty('--i', Math.min(i, 12)));

  /* ---------- Buttons: hold to confirm, and a "working" label on submit ---------- */
  function relabel(btn, html) {
    if (!$('.dyn-label', btn)) { btn.innerHTML = `<span class="dyn-label">${btn.innerHTML}</span>`; btn.classList.add('dyn'); }
    const lab = $('.dyn-label', btn), from = btn.offsetWidth;
    lab.classList.add('out');
    setTimeout(() => {
      lab.innerHTML = html; btn.style.width = 'auto';
      const to = btn.offsetWidth;
      btn.style.width = from + 'px'; btn.offsetWidth; btn.style.width = to + 'px';
      lab.classList.remove('out');
    }, reduce ? 0 : 150);
  }
  function makeHold(btn) {
    const form = btn.closest('form'), original = btn.innerHTML;
    let timer, undoT;
    btn.classList.add('hold');
    btn.setAttribute('aria-description', 'Press and hold to confirm');
    btn.addEventListener('click', e => { if (!btn.dataset.ok) e.preventDefault(); });
    const done = () => {
      btn.classList.remove('holding'); btn.classList.add('done');
      const t = document.createElement('div');
      t.className = 'hold-undo'; t.setAttribute('role', 'status');
      t.innerHTML = '<span>Confirmed</span><button type="button">Undo</button><i></i>';
      document.body.append(t);
      const r = btn.getBoundingClientRect();
      burst(r.left + r.width / 2, r.top + r.height / 2);
      $('button', t).onclick = () => { clearTimeout(undoT); t.remove(); btn.classList.remove('done'); btn.innerHTML = original; };
      undoT = setTimeout(() => { t.remove(); btn.dataset.ok = 1; form ? form.requestSubmit(btn) : btn.click(); }, 3000);
    };
    const start = e => {
      if ((e.type === 'keydown' && e.key !== ' ' && e.key !== 'Enter') || e.repeat) return;
      e.preventDefault(); btn.classList.add('holding'); timer = setTimeout(done, 1200);
    };
    const cancel = () => { clearTimeout(timer); btn.classList.remove('holding'); };
    btn.addEventListener('pointerdown', start); btn.addEventListener('keydown', start);
    ['pointerup', 'pointerleave', 'pointercancel', 'keyup', 'blur'].forEach(ev => btn.addEventListener(ev, cancel));
    btn.addEventListener('contextmenu', e => e.preventDefault());
  }
  $$('button').forEach(b => { if (/^\s*confirm/i.test(b.textContent)) makeHold(b); });
  const VERBS = { Save: 'Saving', Find: 'Finding', Sign: 'Signing in', Link: 'Linking', Connect: 'Connecting', Search: 'Searching' };
  addEventListener('submit', e => {
    const b = e.submitter;
    if (!b || b.classList.contains('hold') || b.classList.contains('icon-btn')) return;
    const verb = b.textContent.trim().split(' ')[0];
    if (verb === 'Save') { const r = b.getBoundingClientRect(); burst(r.left + r.width / 2, r.top + r.height / 2); }
    relabel(b, `<span style="display:inline-flex;gap:8px;align-items:center"><span class="spin"></span>${VERBS[verb] || 'Working'}…</span>`);
  });

  /* ---------- File inputs become drop zones that pull toward a drag ---------- */
  $$('input[type=file]:not([hidden])').forEach(input => {
    const zone = document.createElement('div'), cam = input.capture;
    zone.className = 'dropzone';
    zone.innerHTML = `<span class="dz-icon" aria-hidden="true">${cam ? '<svg class="icon" viewBox="0 0 24 24"><path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/></svg>' : '<svg class="icon" viewBox="0 0 24 24"><path d="M12 4v11M7 10l5 5 5-5M5 20h14"/></svg>'}</span><strong>${cam ? 'Take a photo' : 'Drop files here'}</strong><small>${cam ? 'Opens the camera on your phone' : 'or tap to browse'}</small><span class="dz-files"></span>`;
    input.before(zone); zone.prepend(input);
    const out = $('.dz-files', zone);
    input.addEventListener('change', () => {
      const n = input.files.length;
      out.textContent = n ? (n === 1 ? input.files[0].name : n + ' files selected') : '';
      zone.classList.remove('landed'); zone.offsetWidth; zone.classList.add('landed');
    });
    if (cam) return;
    let depth = 0;
    const reset = () => { zone.classList.remove('armed', 'near'); zone.style.transform = ''; };
    addEventListener('dragenter', e => { if (e.dataTransfer?.types.includes('Files')) { depth++; zone.classList.add('armed'); } });
    addEventListener('dragleave', () => { if (--depth <= 0) { depth = 0; reset(); } });
    addEventListener('dragover', e => {
      if (!zone.classList.contains('armed')) return;
      e.preventDefault();
      const r = zone.getBoundingClientRect(), dx = e.clientX - (r.left + r.width / 2), dy = e.clientY - (r.top + r.height / 2);
      const dist = Math.hypot(dx, dy), reach = Math.max(r.width, r.height) * 1.2;
      if (dist < reach && !reduce) { const k = (1 - dist / reach) * .18; zone.style.transform = `translate(${dx * k}px,${dy * k}px) scale(${1 + k * .3})`; zone.classList.add('near'); }
      else { zone.style.transform = ''; zone.classList.remove('near'); }
    });
    addEventListener('drop', e => {
      if (!zone.classList.contains('armed')) return;
      e.preventDefault(); depth = 0; reset();
      const dt = new DataTransfer();
      [...e.dataTransfer.files].slice(0, input.multiple ? undefined : 1).forEach(f => dt.items.add(f));
      if (!dt.files.length) return;
      input.files = dt.files;
      input.dispatchEvent(new Event('change', { bubbles: true }));
    });
  });

  /* ---------- Scroll edges: fade hints and rubber banding ---------- */
  function rubber(el, X) {
    const can = () => X ? el.scrollWidth > el.clientWidth + 1 : el.scrollHeight > el.clientHeight + 1;
    const atStart = () => (X ? el.scrollLeft : el.scrollTop) <= 0;
    const atEnd = () => X ? el.scrollLeft + el.clientWidth >= el.scrollWidth - 1 : el.scrollTop + el.clientHeight >= el.scrollHeight - 1;
    const set = v => { el.style.transform = v ? `translate${X ? 'X' : 'Y'}(${v}px)` : ''; };
    const release = () => { el.style.transition = 'transform 420ms cubic-bezier(.34,1.56,.64,1)'; set(0); };
    let start = null, acc = 0, wt;
    el.addEventListener('touchstart', e => { if (!can()) return; start = e.touches[0][X ? 'clientX' : 'clientY']; el.style.transition = 'none'; }, { passive: true });
    el.addEventListener('touchmove', e => {
      if (start == null) return;
      const d = e.touches[0][X ? 'clientX' : 'clientY'] - start;
      set((d > 0 && atStart()) || (d < 0 && atEnd()) ? d / (1 + Math.abs(d) / 90) * .5 : 0);
    }, { passive: true });
    el.addEventListener('touchend', () => { if (start == null) return; start = null; release(); });
    el.addEventListener('wheel', e => {
      if (!can()) return;
      const d = -(X ? e.deltaX || e.deltaY : e.deltaY);
      if ((d > 0 && atStart()) || (d < 0 && atEnd())) {
        acc = Math.max(-36, Math.min(36, acc + d * .15));
        el.style.transition = 'transform 80ms linear'; set(acc);
        clearTimeout(wt); wt = setTimeout(() => { acc = 0; release(); }, 120);
      }
    }, { passive: true });
  }
  $$('.table-wrap').forEach(w => {
    const u = () => {
      w.style.setProperty('--ft', w.scrollTop > 4 ? '28px' : '0px');
      w.style.setProperty('--fb', w.scrollTop + w.clientHeight < w.scrollHeight - 4 ? '28px' : '0px');
    };
    w.addEventListener('scroll', u, { passive: true }); u();
    if (!reduce) rubber(w, false);
    /* Home page: the table takes exactly the room left on screen, so only the table scrolls, never the page. */
    if (w.closest('.inventory-list')) {
      const wide = matchMedia('(min-width:768px)');
      const fit = () => {
        w.style.maxHeight = '';
        if (!wide.matches) return u();
        const rest = document.documentElement.scrollHeight - w.offsetHeight;
        w.style.maxHeight = Math.max(240, innerHeight - rest) + 'px';
        u();
      };
      fit(); addEventListener('resize', fit, { passive: true }); wide.addEventListener('change', fit);
      document.fonts && document.fonts.ready.then(fit);
    }
  });
  if (!reduce) $$('.group-strip nav').forEach(el => rubber(el, true));

  /* ---------- Quick find palette: Ctrl/Cmd+K or "/" ---------- */
  const PAGES = [['Inventory', '/inventory/'], ['Dashboard', '/dashboard/'], ['Documents', '/documents/'], ['Scan a label', '/scan/'], ['Add an item', '/items/new/'], ['Upload a document', '/documents/new/']];
  let palette = null, pointer = { x: innerWidth / 2, y: innerHeight / 2 };
  addEventListener('pointerdown', e => { pointer = { x: e.clientX, y: e.clientY }; }, { capture: true, passive: true });
  function knownItems() {
    const seenNames = new Map();
    $$('tr[data-href], a.row, td a').forEach(el => {
      const href = el.dataset?.href || el.getAttribute('href');
      if (!href || href === '#') return;
      if (el.matches('td a') && el.closest('tr[data-href]')) return; // the row itself is already listed
      const name = ($('strong,td a', el) || el).textContent.trim().split('\n')[0];
      if (name && !seenNames.has(name)) seenNames.set(name, [name, href, $('.code', el)?.textContent.trim() || '']);
    });
    return [...seenNames.values()];
  }
  function openPalette() {
    if (palette) return;
    palette = document.createElement('div');
    palette.className = 'cmdk';
    palette.setAttribute('role', 'dialog'); palette.setAttribute('aria-modal', 'true'); palette.setAttribute('aria-label', 'Quick find');
    palette.innerHTML = '<div class="cmdk-box"><input type="search" placeholder="Jump to an item or page..." aria-label="Search" autocomplete="off"><ul class="cmdk-list" role="listbox"></ul></div>';
    document.body.append(palette);
    const box = $('.cmdk-box', palette), r = box.getBoundingClientRect();
    box.style.setProperty('--ox', (pointer.x - r.left) + 'px'); box.style.setProperty('--oy', (pointer.y - r.top) + 'px');
    const input = $('input', palette), list = $('ul', palette), items = knownItems();
    let sel = 0, flat = [];
    const render = () => {
      const q = input.value.toLowerCase().trim(), match = x => !q || x.join(' ').toLowerCase().includes(q);
      flat = [];
      list.innerHTML = [['Items', q ? items.filter(match) : items.slice(0, 5)], ['Pages', PAGES.filter(match)]]
        .filter(g => g[1].length)
        .map(([g, arr]) => `<li class="cmdk-group" role="presentation">${g}</li>` + arr.map(x => {
          flat.push(x[1]);
          return `<li role="option" aria-selected="${flat.length - 1 === sel}"><a href="${esc(x[1])}">${esc(x[0])}<small>${esc(x[2] || '')}</small></a></li>`;
        }).join('')).join('') || '<li class="cmdk-empty">Nothing found</li>';
      if (q && !flat.length) {
        const href = '/inventory/?q=' + encodeURIComponent(q);
        list.innerHTML += `<li role="option" aria-selected="true"><a href="${href}">Search inventory for "${esc(q)}"</a></li>`;
        flat.push(href);
      }
    };
    const close = () => { palette.remove(); palette = null; };
    input.oninput = () => { sel = 0; render(); };
    input.onkeydown = e => {
      if (e.key === 'ArrowDown') { sel = Math.min(sel + 1, flat.length - 1); render(); e.preventDefault(); }
      else if (e.key === 'ArrowUp') { sel = Math.max(sel - 1, 0); render(); e.preventDefault(); }
      else if (e.key === 'Enter' && flat[sel]) location.assign(flat[sel]);
      else if (e.key === 'Escape') close();
    };
    palette.onclick = e => { if (e.target === palette) close(); };
    render(); input.focus();
  }
  document.addEventListener('keydown', e => {
    if ((e.key === 'k' && (e.metaKey || e.ctrlKey)) || (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName))) { e.preventDefault(); openPalette(); }
  });
  if (bar) {
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'cmdk-hint'; b.setAttribute('aria-label', 'Quick find');
    b.innerHTML = '<svg class="icon" aria-hidden="true" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg><span class="lbl">Quick find</span>';
    b.onclick = openPalette;
    bar.prepend(b);
  }

  /* ---------- Motion: ripple, celebration sparks, navigation feedback ---------- */
  addEventListener('pointerdown', e => {
    const t = e.target.closest('button,.btn,a.row,.group-strip a');
    if (!t || reduce || t.classList.contains('hold')) return;
    const r = t.getBoundingClientRect(), s = Math.max(r.width, r.height) * 2.2, d = document.createElement('span');
    d.className = 'ripple';
    d.style.cssText = `width:${s}px;height:${s}px;left:${e.clientX - r.left}px;top:${e.clientY - r.top}px`;
    t.append(d);
    d.addEventListener('animationend', () => d.remove());
  }, { passive: true });

  function burst(x, y) {
    if (reduce) return;
    const cols = ['var(--accent)', 'var(--ok)', 'var(--warn)', 'var(--info)'];
    for (let i = 0; i < 14; i++) {
      const s = document.createElement('i');
      s.className = 'spark'; s.style.left = x + 'px'; s.style.top = y + 'px'; s.style.background = cols[i % cols.length];
      document.body.append(s);
      const a = (i / 14) * Math.PI * 2 + Math.random() * .4, d = 50 + Math.random() * 40, dx = Math.cos(a) * d, dy = Math.sin(a) * d;
      s.animate([
        { transform: 'translate(0,0) rotate(0) scale(1)' },
        { transform: `translate(${dx * .65}px,${dy * .65 - 24}px) rotate(180deg) scale(1)`, offset: .5 },
        { transform: `translate(${dx}px,${dy + 18}px) rotate(320deg) scale(0)` }
      ], { duration: 560, easing: 'cubic-bezier(.2,.8,.2,1)' }).onfinish = () => s.remove();
    }
  }

  addEventListener('click', e => {
    if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
    const row = e.target.closest('tr[data-href]'), a = e.target.closest('a[href]');
    const href = row?.dataset.href || a?.getAttribute('href');
    if (!href || href.startsWith('#') || a?.target === '_blank') return;
    // The clicked title morphs into the next page's heading
    const title = row ? $('td a', row) : a.classList.contains('row') ? ($('strong', a) || a) : null;
    if (title) { const h = $('.house-heading h1'); if (h) h.style.viewTransitionName = 'none'; title.style.viewTransitionName = 'page-title'; }
    setTimeout(() => {
      if (document.visibilityState === 'visible' && !$('.nav-progress')) { const p = document.createElement('div'); p.className = 'nav-progress'; document.body.append(p); }
    }, 150);
  });
  addEventListener('pageshow', () => $('.nav-progress')?.remove());

  /* ---------- Dashboard ---------- */
  $$('[data-chart]').forEach(el => {
    let data;
    try { data = JSON.parse(el.dataset.chart); } catch (e) { return; }
    const max = Math.max(...data.map(d => d[1])), top = data.findIndex(d => d[1] === max);
    el.innerHTML = data.map(([k, v], i) => `<div class="bar-row${i === top ? ' top' : ''}" title="${esc(k)}: ${esc(v.toLocaleString('en-GB'))}"><span class="bar-label">${esc(k)}</span><span class="bar-track"><span class="bar" style="--w:${(v / max * 100).toFixed(1)}%"></span></span><span class="bar-val">${esc(v.toLocaleString('en-GB'))}</span></div>`).join('');
    if (!reduce && !seen) $$('.bar', el).forEach((b, i) => b.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 240, delay: 450 + i * 40, easing: 'ease-out', fill: 'backwards' }));
  });
  $$('.kpi').forEach(k => { if (/warrant|awaiting|review/i.test(k.textContent) && parseFloat($('strong', k)?.textContent) > 0) k.classList.add('alert'); });
  $$('section.panel').forEach(s => { if (/needs attention/i.test($('h2', s)?.textContent || '')) s.classList.add('attention'); });

  /* ---------- Item editor: live label preview and section fill counts ---------- */
  const editor = $('form.item-editor');
  if (editor) {
    const field = n => $(`[name="${n}"]`, editor);
    const value = el => !el ? '' : el.tagName === 'SELECT' ? (el.options[el.selectedIndex]?.value ? el.options[el.selectedIndex].text : '') : el.value.trim();
    const name = field('name');
    if (name && !name.placeholder) name.placeholder = 'What is it?';
    const sync = () => {
      $$('[data-live]', editor).forEach(t => { const v = value(field(t.dataset.live)); t.textContent = v || t.dataset.empty; t.classList.toggle('is-empty', !v); });
      $$('.sheet-section', editor).forEach(s => {
        const c = $('.fill-count', s);
        if (!c) return;
        // Required number fields carry defaults, so they don't count as "filled in"
        const f = [...$$('input:not([type=hidden]):not([type=file]),input[name=collections],textarea,select', s)].filter(i => !(i.type === 'number' && i.required));
        const n = f.filter(i => i.type === 'checkbox' ? i.checked : !!value(i)).length;
        c.textContent = f.length ? `${n} of ${f.length}` : '';
        c.classList.toggle('has', n > 0);
      });
    };
    editor.addEventListener('input', sync); editor.addEventListener('change', sync);

    /* Group picker: chips for existing groups plus "New group"; submits the same comma list */
    $$('input[name="collections"]', editor).forEach(input => {
      const split = s => (s || '').split(',').map(x => x.trim()).filter(Boolean);
      const known = split(input.dataset.groups), chosen = split(input.value);
      chosen.forEach(g => { if (!known.includes(g)) known.push(g); });
      input.type = 'hidden';
      const box = document.createElement('div');
      box.className = 'group-picker'; box.setAttribute('role', 'group');
      const lbl = $(`label[for="${input.id}"]`);
      if (lbl) { lbl.id ||= input.id + '_label'; box.setAttribute('aria-labelledby', lbl.id); }
      input.after(box);
      const save = () => { input.value = chosen.join(', '); input.dispatchEvent(new Event('change', { bubbles: true })); };
      const add = document.createElement('button');
      add.type = 'button'; add.className = 'group-chip add'; add.textContent = '+ New group';
      box.append(add);
      const chip = g => {
        const b = document.createElement('button');
        b.type = 'button'; b.className = 'group-chip'; b.textContent = g;
        b.setAttribute('aria-pressed', chosen.includes(g));
        b.onclick = () => { const i = chosen.indexOf(g); i > -1 ? chosen.splice(i, 1) : chosen.push(g); b.setAttribute('aria-pressed', i < 0); save(); };
        box.insertBefore(b, add);
        return b;
      };
      known.forEach(chip);
      add.onclick = () => {
        const wrap = document.createElement('span'), f = document.createElement('input');
        wrap.className = 'group-new';
        f.type = 'text'; f.placeholder = 'Group name'; f.maxLength = 60; f.setAttribute('aria-label', 'New group name');
        wrap.append(f); box.replaceChild(wrap, add); f.focus();
        const done = ok => {
          const v = f.value.trim();
          box.replaceChild(add, wrap);
          if (ok && v) {
            const ex = known.find(k => k.toLowerCase() === v.toLowerCase());
            if (!ex) { known.push(v); chosen.push(v); chip(v).setAttribute('aria-pressed', 'true'); }
            else if (!chosen.includes(ex)) { chosen.push(ex); [...$$('.group-chip', box)].find(c => c.textContent === ex)?.setAttribute('aria-pressed', 'true'); }
            save();
          }
          add.focus();
        };
        f.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); done(true); } else if (e.key === 'Escape') done(false); };
        f.onblur = () => { if (wrap.isConnected) done(true); };
      };
    });
    sync();
  }

  /* Entrance safety net: force the final state once the entrance has had time to play */
  setTimeout(() => root.classList.add('echo-done'), 1800);
})();

/* "Search the web" on the item form: search for what is typed now (make and model, else the name) */
document.addEventListener('click', event => {
  const link = event.target.closest('a[data-web-search]');
  if (!link) return;
  const form = link.closest('form');
  const value = name => (form?.querySelector(`[name="${name}"]`)?.value || '').trim();
  const query = [value('manufacturer'), value('model')].filter(Boolean).join(' ') || value('name');
  if (!query) { event.preventDefault(); form?.querySelector('[name="name"]')?.focus(); return; }
  const url = new URL('https://www.google.com/search');
  url.searchParams.set('q', query);
  if (link.dataset.webSearch === 'images') url.searchParams.set('udm', '2');
  link.href = url.href;
});

// Split download menu: close when a format is picked, on a click elsewhere, or on Escape.
document.addEventListener('click', e => {
  document.querySelectorAll('details.split-menu[open]').forEach(menu => {
    if (!menu.contains(e.target) || e.target.closest('.split-options a')) menu.open = false;
  });
});
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  document.querySelectorAll('details.split-menu[open]').forEach(menu => { menu.open = false; menu.querySelector('summary').focus(); });
});

// Pick sheets: "Link items" and "Link a document" open a searchable, multi-select list.
document.addEventListener('click', e => {
  const opener = e.target.closest('[data-sheet]');
  if (opener) { const d = document.getElementById(opener.dataset.sheet); if (d) { d.showModal(); d.querySelector('.sheet-search')?.focus({ preventScroll: true }); } return; }
  const sheet = e.target.closest('dialog.pick-sheet');
  if (e.target.closest('.sheet-close') || (sheet && e.target === sheet)) sheet?.close();
});
document.addEventListener('input', e => {
  const search = e.target.closest('.pick-sheet .sheet-search');
  if (!search) return;
  const q = search.value.trim().toLowerCase();
  const list = search.closest('form').querySelector('.pick-list');
  let shown = 0;
  list.querySelectorAll('.pick').forEach(row => { const hit = !q || row.textContent.toLowerCase().includes(q); row.hidden = !hit; if (hit) shown++; });
  const none = list.querySelector('.pick-none'); if (none) none.hidden = shown > 0;
});
document.addEventListener('change', e => {
  const form = e.target.closest('.pick-sheet form');
  if (!form || e.target.type !== 'checkbox') return;
  const done = form.querySelector('.sheet-done');
  const n = form.querySelectorAll('.pick input:checked').length;
  done.disabled = n === 0;
  done.textContent = n === 0 ? 'Link' : `Link ${n} ${n === 1 ? done.dataset.one : done.dataset.many}`;
});

// Inventory and document search filter as you type. On the inventory, Enter still jumps straight to an item when a full label number is typed.
document.querySelectorAll('input[data-live-results]').forEach(input => {
  const results = document.getElementById(input.dataset.liveResults);
  if (!results) return;
  const form = input.form;
  let timer, pending;
  const refresh = async () => {
    const params = new URLSearchParams(new FormData(form));
    params.delete('find');
    if (!params.get('q')) params.delete('q');
    const url = `${form.action}${params.toString() ? '?' + params : ''}`;
    pending?.abort(); pending = new AbortController();
    try {
      const response = await fetch(url, { signal: pending.signal, headers: { 'X-Requested-With': 'live-search' } });
      // Signed out meanwhile (or sign-in turned off): go to the sign-in page rather than silently stop updating.
      if (response.redirected && new URL(response.url).pathname === '/login/') { location.assign(response.url); return; }
      if (!response.ok) return;
      const html = await response.text();
      const next = new DOMParser().parseFromString(html, 'text/html').getElementById(results.id);
      if (!next) return;
      results.innerHTML = next.innerHTML;
      results.classList.add('seen');
      history.replaceState(null, '', url);
    } catch (e) { if (e.name !== 'AbortError') throw e; }
  };
  input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(refresh, 180); });
});

/* ---------- Branding page: preset swatches, colour picker and logo preview ---------- */
document.querySelectorAll('[data-brand-form]').forEach(form => {
  const text = form.querySelector('[data-colour-text]'), picker = form.querySelector('[data-colour-picker]');
  const swatches = [...form.querySelectorAll('[data-swatch]')];
  const choose = hex => {
    hex = hex.toUpperCase();
    if (!/^#[0-9A-F]{6}$/.test(hex)) return;
    text.value = hex; picker.value = hex;
    swatches.forEach(s => s.setAttribute('aria-pressed', String(s.dataset.swatch.toUpperCase() === hex)));
  };
  swatches.forEach(s => s.addEventListener('click', () => choose(s.dataset.swatch)));
  picker.addEventListener('input', () => choose(picker.value));
  text.addEventListener('change', () => choose(text.value.startsWith('#') ? text.value : '#' + text.value));
  const input = form.querySelector('[data-logo-input]'), preview = form.querySelector('[data-logo-preview]');
  input && input.addEventListener('change', () => {
    const file = input.files[0];
    if (!file) return;
    const img = document.createElement('img');
    img.alt = 'Chosen logo'; img.src = URL.createObjectURL(file);
    preview.replaceChildren(img);
  });
});

/* ---------- Windows app: keep the app's own pages in its window ----------
   New-tab links to this app would open the default browser, which isn't signed in to the
   desktop app. Links to other sites (Search the web) still open in the browser. */
if ('desktop' in document.documentElement.dataset) {
  document.addEventListener('click', e => {
    const link = e.target.closest && e.target.closest('a[target=_blank]');
    if (link && link.origin === location.origin) link.removeAttribute('target');
  }, true);
}

// Inside the Home Inventory phone app: a way back to the app's list of homes. Signing out goes back there
// too, instead of leaving the phone on this hub's sign-in page.
if (/HomeInventoryApp/.test(navigator.userAgent)) {
  const appHome = (/Android/.test(navigator.userAgent) ? 'https://localhost/' : 'capacitor://localhost/') + '?switch=1';
  const bar = document.querySelector('.bar-actions');
  if (bar) {
    const home = document.createElement('a');
    home.className = 'icon-btn switch-home';
    home.href = appHome;
    home.title = 'Switch home';
    home.setAttribute('aria-label', 'Switch home');
    home.innerHTML = '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 11 12 4l9 7 M5 10v10h14V10 M10 20v-6h4v6"/></svg>';
    bar.prepend(home);
  }
  document.addEventListener('submit', e => {
    const form = e.target;
    if (!(form instanceof HTMLFormElement) || !form.matches('form.signout')) return;
    e.preventDefault();
    fetch(form.action, { method: 'POST', body: new FormData(form), credentials: 'same-origin', redirect: 'manual' })
      .catch(() => {})
      .finally(() => { location.href = appHome; });
  }, true);
  const login = document.querySelector('.login');
  if (login) {
    const back = document.createElement('a');
    back.className = 'switch-home-link';
    back.href = appHome;
    back.textContent = 'Choose a different home';
    login.append(back);
  }
}

// Phones: the header's buttons fold into a Menu with a word on each, so none run off the screen.
// Quick find stays in the bar. Wider screens keep the row of icons (style.css).
{
  const bar = document.querySelector('.bar-actions');
  if (bar) {
    const menu = document.createElement('div');
    menu.className = 'bar-menu';
    menu.id = 'bar-menu';
    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.className = 'icon-btn menu-toggle';
    toggle.setAttribute('aria-label', 'Menu');
    toggle.setAttribute('aria-controls', 'bar-menu');
    toggle.setAttribute('aria-expanded', 'false');
    toggle.innerHTML = '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>';
    for (const el of [...bar.children]) {
      if (el.classList.contains('cmdk-hint')) continue;
      menu.append(el);
      const target = el.matches('form') ? el.querySelector('button') : el;
      if (!target) continue;
      const word = el.classList.contains('theme-toggle') ? 'Light or dark' : target.getAttribute('aria-label') || target.title;
      if (word) target.append(Object.assign(document.createElement('span'), { className: 'menu-label', textContent: word }));
    }
    bar.append(toggle, menu);
    const show = open => { menu.classList.toggle('open', open); toggle.setAttribute('aria-expanded', String(open)); };
    toggle.addEventListener('click', e => { e.stopPropagation(); show(!menu.classList.contains('open')); });
    document.addEventListener('click', e => { if (!menu.contains(e.target)) show(false); });
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && menu.classList.contains('open')) { show(false); toggle.focus(); } });
  }
}
