// Home Inventory companion app: find the household's hub (on this Wi-Fi, by QR code or by address),
// remember it, and open it. The hub serves the real app, so it looks the same as on the computer.
'use strict';

const SERVICE = '_home-inventory._tcp.';
const PORT = 8381;
const KEY = 'home-inventory.hubs';
const LAST = 'home-inventory.last';
const plugins = (window.Capacitor && window.Capacitor.Plugins) || {};
const $ = id => document.getElementById(id);

const saved = () => { try { return JSON.parse(localStorage.getItem(KEY)) || []; } catch { return []; } };
const store = hubs => localStorage.setItem(KEY, JSON.stringify(hubs));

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

function remember(url, info) {
  const hub = { id: info.id, url, name: info.name, house: info.house, accent: info.accent, logo: info.logo ? url + info.logo : '' };
  store([hub, ...saved().filter(h => h.id !== info.id)]);
  localStorage.setItem(LAST, info.id);
  return hub;
}

async function connect(address) {
  const url = normalise(address);
  if (!url) { status('That doesn\'t look like an address.', true); return; }
  status('Connecting to ' + url.replace(/^https?:\/\//, '') + '…');
  try {
    const info = await hubInfo(url);
    remember(url, info);
    location.href = url + '/';
  } catch {
    status('Couldn\'t reach Home Inventory at ' + url.replace(/^https?:\/\//, '') + '. Check the phone is on the same Wi-Fi and the hub is switched on.', true);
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
  text.append(Object.assign(document.createElement('strong'), { textContent: hub.name || 'Home Inventory' }),
              Object.assign(document.createElement('small'), { textContent: subtitle }));
  button.append(mark, text);
  button.addEventListener('click', () => connect(hub.url));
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
  if (!zeroconf) { $('searching').textContent = 'Scan the QR code on the hub\'s Devices page, or type its address.'; return; }
  Promise.resolve(zeroconf.watch({ type: SERVICE, domain: 'local.' }, result => {
    const service = result && result.service;
    if (!service || result.action !== 'resolved') return;
    const address = (service.ipv4Addresses || [])[0];
    const txt = service.txtRecord || {};
    if (!address || !txt.id) return;
    const url = `http://${address}:${service.port}`;
    found.set(txt.id, { id: txt.id, url, name: txt.name, house: txt.house });
    // A saved hub whose address changed (new router lease): follow it.
    const hubs = saved();
    const match = hubs.find(h => h.id === txt.id);
    if (match && match.url !== url) { match.url = url; store(hubs); drawSaved(); }
    drawFound();
  })).catch(() => { $('searching').textContent = 'Couldn\'t search this network. Scan the QR code instead.'; });
  setTimeout(() => { if (!found.size) $('searching').textContent = 'No hubs found yet. Scan the QR code on the hub\'s Devices page.'; }, 8000);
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
    let address = value;
    try { address = JSON.parse(value).hub || value; } catch { /* a plain address */ }
    connect(address);
  } catch (error) {
    if (!/cancel/i.test(String(error && error.message))) status('Couldn\'t scan: ' + (error && error.message || error), true);
  }
}

// ---------- start ----------

$('scan').addEventListener('click', scan);
$('manual').addEventListener('submit', event => { event.preventDefault(); connect($('address').value); });
drawSaved();
discover();

// Reopen the last home straight away, unless the person came back here on purpose ("Switch home").
(async () => {
  if (new URLSearchParams(location.search).has('switch')) return;
  const last = saved().find(h => h.id === localStorage.getItem(LAST));
  if (!last) return;
  status('Opening ' + (last.name || 'your home') + '…');
  try {
    const info = await hubInfo(last.url, 2500);
    remember(last.url, info);
    location.href = last.url + '/';
  } catch {
    status((last.name || 'Your home') + ' isn\'t reachable right now. Is the hub switched on, and is this phone on the same Wi-Fi?', true);
  }
})();
