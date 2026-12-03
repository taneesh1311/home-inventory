// Home Inventory companion app: find the household's hub (on this Wi-Fi, by QR code or by address),
// remember it, and open it. The hub serves the real app, so it looks the same as on the computer.
'use strict';

const SERVICE = '_home-inventory._tcp.';
const PORT = 8381;
const KEY = 'home-inventory.hubs';
const LAST = 'home-inventory.last';
// Home Inventory Cloud (Away from home). Empty until the service is launched; the sign-in stays hidden.
const CLOUD = '';
const plugins = (window.Capacitor && window.Capacitor.Plugins) || {};
const $ = id => document.getElementById(id);

const saved = () => { try { return JSON.parse(localStorage.getItem(KEY)) || []; } catch { return []; } };
const store = hubs => localStorage.setItem(KEY, JSON.stringify(hubs));

// ---------- the saved copy: every item kept on this phone, for when the hub is asleep or out of reach ----------
// Each paired home gives this app its own key (it arrives on ?linked=<hub id>&key=…&next=… after pairing).
const KEYS = 'home-inventory.keys';
const COPY = id => 'home-inventory.copy.' + id;
const keys = () => { try { return JSON.parse(localStorage.getItem(KEYS)) || {}; } catch { return {}; } };
const copyOf = id => { try { return JSON.parse(localStorage.getItem(COPY(id))); } catch { return null; } };
function setKey(id, key) {
  const all = keys();
  if (key) all[id] = key; else delete all[id];
  localStorage.setItem(KEYS, JSON.stringify(all));
}

async function refreshCopy(url, id, timeout = 2500) {
  const key = keys()[id];
  if (!key) return;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const response = await fetch(url + '/api/snapshot', { headers: { Authorization: 'Bearer ' + key }, signal: controller.signal, cache: 'no-store' });
    if (response.status === 401) { setKey(id, ''); return; }  // unpaired on the hub: stop trying
    const data = await response.json();
    if (data.id === id && Array.isArray(data.items)) localStorage.setItem(COPY(id), JSON.stringify(data));
  } catch { /* keep the copy we have */ } finally { clearTimeout(timer); }
}

// Open a home: first refresh its saved copy (quickly), then go there. A phone with no key yet asks the hub
// for one on the way (/pair/key/ signs in if needed, hands the key over and comes back).
async function openHub(url, info) {
  await refreshCopy(url, info.id);
  location.href = url + (keys()[info.id] || !info.saved_copy ? '/' : '/pair/key/');
}

function when(iso) {
  const d = new Date(iso), now = new Date();
  const time = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  if (d.toDateString() === now.toDateString()) return time + ' today';
  return d.toLocaleDateString([], { day: 'numeric', month: 'short' }) + ', ' + time;
}

function offerCopy(hub) {
  const copy = hub && copyOf(hub.id);
  const old = document.querySelector('.copy-offer');
  if (old) old.remove();
  if (!copy) return;
  const button = Object.assign(document.createElement('button'), { type: 'button', className: 'copy-offer secondary',
                                textContent: 'Open the saved copy (from ' + when(copy.generated) + ')' });
  button.addEventListener('click', () => showCopy(hub.id));
  $('status').after(button);
}

function showCopy(id) {
  const copy = copyOf(id);
  if (!copy) return;
  $('home').hidden = true;
  $('copy').hidden = false;
  $('copy-name').textContent = copy.name || 'Your home';
  $('copy-when').textContent = 'Saved copy from ' + when(copy.generated) + '. Read only: changes need the hub.';
  const search = $('copy-search');
  search.value = '';
  const draw = () => {
    const words = search.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const matches = copy.items.filter(item => {
      const text = [item.name, item.code, item.location, item.category, item.manufacturer, item.model, ...(item.groups || [])].join(' ').toLowerCase();
      return words.every(w => text.includes(w) || item.code.includes(w.replace(/\s/g, '')));
    });
    $('copy-count').textContent = matches.length + (matches.length === 1 ? ' item' : ' items');
    $('copy-list').replaceChildren(...matches.slice(0, 300).map(item => {
      const row = document.createElement('details');
      row.className = 'copy-item';
      const summary = document.createElement('summary');
      summary.append(Object.assign(document.createElement('strong'), { textContent: item.name }),
                     Object.assign(document.createElement('small'), { textContent: item.code.slice(0, 4) + ' ' + item.code.slice(4) + (item.location ? ' · ' + item.location : '') + ' · ' + item.status }));
      const facts = document.createElement('dl');
      for (const [label, value] of [['Groups', (item.groups || []).join(', ')], ['Category', item.category], ['Make', item.manufacturer],
                                    ['Model', item.model], ['Serial', item.serial], ['Warranty ends', item.warranty_end],
                                    ['Service due', item.service_due], ['Notes', item.notes]]) {
        if (!value) continue;
        facts.append(Object.assign(document.createElement('dt'), { textContent: label }), Object.assign(document.createElement('dd'), { textContent: value }));
      }
      row.append(summary, facts);
      return row;
    }));
  };
  search.oninput = draw;
  draw();
  window.scrollTo(0, 0);
}
$('copy-back').addEventListener('click', () => { $('copy').hidden = true; $('home').hidden = false; });

// Coming back from pairing on a hub: keep the key for its saved copy, then carry on to the hub.
{
  const params = new URLSearchParams(location.search);
  const next = params.get('next') || '';
  if (params.get('linked') && params.get('key')) {
    setKey(params.get('linked'), params.get('key'));
    history.replaceState(null, '', location.pathname + '?switch=1');
    if (/^https?:\/\//.test(next)) refreshCopy(new URL(next).origin, params.get('linked'), 4000).finally(() => location.replace(next));
  }
}

function status(text, error = false) {
  const el = $('status');
  el.hidden = !text;
  el.textContent = text || '';
  el.classList.toggle('error', error);
}

// "192.168.1.50", "nas.local:8381", "http://x:8381/inventory/" -> "http://x:8381"
function normalise(address) {
  let text = String(address || '').trim();
  if (!text) return '';
  if (!/^https?:\/\//i.test(text)) text = 'http://' + text;
  try {
    const url = new URL(text);
    if (!url.port && url.protocol === 'http:') url.port = String(PORT);
    return url.origin;
  } catch { return ''; }
}

async function hubInfo(url, timeout = 4000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const response = await fetch(url + '/api/hub/info', { signal: controller.signal, cache: 'no-store' });
    const info = await response.json();
    if (info.app !== 'home-inventory') throw new Error('not a hub');
    return info;
  } finally { clearTimeout(timer); }
}

// A hub has its home-network address (url) and, with Away from home on, an https address (remote).
function remember(url, info, local) {
  const before = saved().find(h => h.id === info.id) || {};
  const remote = /^https:\/\//.test(info.remote || '') ? info.remote : '';
  const home = local || (url === remote ? before.url || url : url);
  const hub = { id: info.id, url: home, remote, name: info.name, house: info.house, accent: info.accent,
                logo: info.logo ? url + info.logo : '' };
  store([hub, ...saved().filter(h => h.id !== info.id)]);
  localStorage.setItem(LAST, info.id);
  return hub;
}

// Home network first (quick), then the https address: the same app works on Wi-Fi and on mobile data.
async function reach(urls, timeout) {
  for (const url of urls.filter(Boolean)) {
    try { return { url, info: await hubInfo(url, timeout) }; } catch { /* try the next one */ }
  }
  return null;
}

// "Taneesh's iPhone" isn't available to a web view; the hub shows the kind of phone and when it was paired.
const DEVICE = /iPad/.test(navigator.userAgent) ? 'iPad' : /Android/.test(navigator.userAgent) ? 'Android phone' : 'iPhone';

async function connect(address, remote = '', pair = '') {
  const url = normalise(address);
  if (!url) { status('That doesn\'t look like an address.', true); return; }
  status('Connecting to ' + url.replace(/^https?:\/\//, '') + '…');
  const found = await reach([url, normalise(remote)], 4000);
  if (found) {
    remember(found.url, found.info, url.startsWith('http://') ? url : '');
    // A pairing code signs this phone in for good, without typing a password.
    if (pair) location.href = found.url + '/pair/?' + new URLSearchParams({ code: pair, device: DEVICE });
    else openHub(found.url, found.info);
  } else {
    status('Couldn\'t reach a hub at ' + url.replace(/^https?:\/\//, '') + '. Check the phone is on the same Wi-Fi and the hub is switched on.', true);
    offerCopy(saved().find(h => h.url === url || normalise(h.remote) === url));
  }
}

function hubButton(hub, subtitle) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'hub';
  button.style.setProperty('--hub', hub.accent || '');
  const mark = hub.logo ? Object.assign(document.createElement('img'), { src: hub.logo, alt: '' }) : Object.assign(document.createElement('i'), { className: 'dot' });
  mark.onerror = () => mark.replaceWith(Object.assign(document.createElement('i'), { className: 'dot' }));
  const text = document.createElement('span');
  text.append(Object.assign(document.createElement('strong'), { textContent: hub.name || 'Home' }),
              Object.assign(document.createElement('small'), { textContent: subtitle }));
  button.append(mark, text);
  button.addEventListener('click', () => connect(hub.url, hub.remote));
  return button;
}

function drawSaved() {
  const list = $('saved');
  const hubs = saved();
  list.replaceChildren(...hubs.map(hub => {
    const row = document.createElement('li');
    row.className = 'row';
    const forget = Object.assign(document.createElement('button'), { type: 'button', className: 'forget', textContent: 'Forget' });
    forget.addEventListener('click', () => {
      if (!confirm('Forget ' + (hub.name || 'this home') + ' on this phone? Nothing on the hub is deleted.')) return;
      store(saved().filter(h => h.id !== hub.id));
      drawSaved();
      drawFound();
    });
    row.append(hubButton(hub, hub.url.replace(/^https?:\/\//, '')), forget);
    return row;
  }));
  $('saved-section').hidden = !hubs.length;
}

// ---------- finding hubs on this Wi-Fi (Bonjour / mDNS, native apps only) ----------

const found = new Map();

function drawFound() {
  const known = new Set(saved().map(h => h.id));
  const fresh = [...found.values()].filter(h => !known.has(h.id));
  $('found').replaceChildren(...fresh.map(hub => {
    const row = document.createElement('li');
    row.append(hubButton(hub, 'Tap to connect'));
    return row;
  }));
  if (found.size) {
    $('searching').hidden = fresh.length > 0;
    $('searching').textContent = 'Your saved homes are the only ones here.';
  }
}

function discover() {
  const zeroconf = plugins.ZeroConf;
  if (!zeroconf) { $('searching').textContent = 'Scan the QR code on the hub\'s Phones and devices page, or type its address.'; return; }
  Promise.resolve(zeroconf.watch({ type: SERVICE, domain: 'local.' }, result => {
    const service = result && result.service;
    if (!service || result.action !== 'resolved') return;
    const address = (service.ipv4Addresses || [])[0];
    const txt = service.txtRecord || {};
    if (!address || !txt.id) return;
    const url = `http://${address}:${service.port}`;
    if (!found.has(txt.id)) {
      // Ask the hub for its logo and colour so the list shows the household's own mark.
      hubInfo(url).then(info => {
        const hub = found.get(txt.id);
        if (hub && info.id === txt.id) { Object.assign(hub, { accent: info.accent, logo: info.logo ? url + info.logo : '' }); drawFound(); }
      }).catch(() => {});
    }
    found.set(txt.id, { ...found.get(txt.id), id: txt.id, url, name: txt.name, house: txt.house });
    // A saved hub whose address changed (new router lease): follow it.
    const hubs = saved();
    const match = hubs.find(h => h.id === txt.id);
    if (match && match.url !== url) { match.url = url; store(hubs); drawSaved(); }
    drawFound();
  })).catch(() => { $('searching').textContent = 'Couldn\'t search this network. Scan the QR code instead.'; });
  setTimeout(() => { if (!found.size) $('searching').textContent = 'No hubs found yet. Scan the QR code on the hub\'s Phones and devices page.'; }, 8000);
}

// ---------- QR code from the hub's Devices page: {"hub": "http://...:8381", "id": "..."} ----------

async function scan() {
  const scanner = plugins.BarcodeScanner;
  if (!scanner) { status('Scanning needs the phone app. Type the address instead.', true); return; }
  try {
    if (window.Capacitor.getPlatform() === 'android') {
      const { available } = await scanner.isGoogleBarcodeScannerModuleAvailable();
      if (!available) { status('Getting the scanner ready, try again in a moment…'); await scanner.installGoogleBarcodeScannerModule(); return; }
    }
    const { camera } = await scanner.requestPermissions();
    if (camera !== 'granted' && camera !== 'limited') { status('Allow camera access in Settings to scan the code.', true); return; }
    const { barcodes } = await scanner.scan({ formats: ['QR_CODE'] });
    const value = barcodes && barcodes[0] && barcodes[0].rawValue;
    if (!value) return;
    let address = value, remote = '', pair = '';
    try { const code = JSON.parse(value); address = code.hub || value; remote = code.remote || ''; pair = code.pair || ''; } catch { /* a plain address */ }
    connect(address, remote, pair);
  } catch (error) {
    if (!/cancel/i.test(String(error && error.message))) status('Couldn\'t scan: ' + (error && error.message || error), true);
  }
}

// ---------- Away from home: sign in to Home Inventory Cloud to find the household's homes ----------

async function cloudSignIn(email, password) {
  status('Signing in…');
  try {
    const call = async (path, options) => {
      const response = await fetch(CLOUD + path, { ...options, cache: 'no-store' });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.error || 'YourInventory Cloud answered ' + response.status);
      return body;
    };
    const { token } = await call('/api/account', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                                   body: JSON.stringify({ email, password, create: false }) });
    const { hubs } = await call('/api/hubs', { headers: { Authorization: 'Bearer ' + token } });
    if (!hubs.length) { status('No homes are linked to this account yet. Turn on Away from home on the hub first.', true); return; }
    let added = 0;
    for (const hub of hubs) {
      if (!/^https:\/\//.test(hub.url)) continue;
      try { remember(hub.url, await hubInfo(hub.url, 6000)); added++; } catch { /* that hub is switched off */ }
    }
    $('cloud-password').value = '';
    drawSaved();
    status(added ? 'Found ' + added + (added === 1 ? ' home.' : ' homes.') + ' Tap one to open it.'
                 : 'Your homes are linked but not reachable right now. Is the hub switched on?', !added);
  } catch (error) {
    status(String(error && error.message || 'Couldn\'t sign in.'), true);
  }
}

// ---------- start ----------

$('scan').addEventListener('click', scan);
$('manual').addEventListener('submit', event => { event.preventDefault(); connect($('address').value, '', $('pair-code').value.trim()); });
if (CLOUD) {
  $('cloud-section').hidden = false;
  $('cloud').addEventListener('submit', event => {
    event.preventDefault();
    cloudSignIn($('cloud-email').value.trim(), $('cloud-password').value);
  });
}
drawSaved();
discover();

// Saved homes: pick up any change of name, logo or colour made on the hub since this phone last opened it.
for (const hub of saved()) {
  reach([hub.url, hub.remote], 3000).then(found => {
    if (!found || found.info.id !== hub.id) return;
    const { info, url } = found;
    store(saved().map(h => h.id !== hub.id ? h : { ...h, name: info.name, house: info.house, accent: info.accent,
                                                   logo: info.logo ? url + info.logo : '' }));
    drawSaved();
  });
}

// Reopen the last home straight away, unless the person came back here on purpose ("Switch home").
(async () => {
  if (new URLSearchParams(location.search).has('switch') || new URLSearchParams(location.search).has('linked')) return;
  const last = saved().find(h => h.id === localStorage.getItem(LAST));
  if (!last) return;
  status('Opening ' + (last.name || 'your home') + '…');
  const found = await reach([last.url, last.remote], 2500);
  if (found) {
    remember(found.url, found.info, last.url);
    openHub(found.url, found.info);
  } else {
    status((last.name || 'Your home') + ' isn\'t reachable right now. Is the hub switched on' +
           (last.remote ? '?' : ', and is this phone on the same Wi-Fi?'), true);
    offerCopy(last);
  }
})();
