// Home Inventory Cloud: accounts, "which hub is whose", tunnel set-up and sticker links.
//
//   POST /api/account          {email, password, create}  -> {token}            sign in, or create the account
//   POST /api/hubs             {hub_id, slug, name}       -> {hostname, url, tunnel_token, sticker_base}
//   GET  /api/hubs                                       -> {hubs: [{hub_id, name, url}]}
//   GET  /i/<slug>/<8 digits>                             -> 302 https://<slug>.<DOMAIN>/items/<code>/
//
// Hubs are reached at https://<slug>.<DOMAIN> through a Cloudflare Tunnel that each hub opens outwards,
// so nobody changes router settings. This Worker never sees inventory data: only account details and
// the hub's address pass through it.

const SESSION_DAYS = 30;
const ITERATIONS = 100000;           // the most Workers' PBKDF2 allows
const FAIL_WINDOW = 15 * 60;
const FAIL_LIMIT = 10;
const RESERVED = new Set(["www", "api", "app", "apps", "mail", "admin", "cloud", "help", "status", "docs",
  "login", "account", "support", "static", "assets", "blog", "dev", "test", "staging"]);
const SLUG = /^[a-z0-9][a-z0-9-]{1,28}[a-z0-9]$/;
const EMAIL = /^[^\s@]{1,64}@[^\s@]{1,190}\.[^\s@]{2,}$/;

const enc = new TextEncoder();
const now = () => Math.floor(Date.now() / 1000);
const b64 = bytes => btoa(String.fromCharCode(...new Uint8Array(bytes)));
const unb64 = text => Uint8Array.from(atob(text), c => c.charCodeAt(0));

function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" },
  });
}
const fail = (status, error) => json({ error }, status);

async function sha256(text) {
  return b64(await crypto.subtle.digest("SHA-256", enc.encode(text)));
}

async function hashPassword(password, salt, iterations) {
  const key = await crypto.subtle.importKey("raw", enc.encode(password), "PBKDF2", false, ["deriveBits"]);
  return b64(await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt, iterations }, key, 256));
}

function sameText(a, b) {          // constant-time comparison of two base64 strings
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

async function tooManyFailures(env, keys) {
  for (const key of keys) {
    const row = await env.DB.prepare("SELECT COUNT(*) AS n FROM failures WHERE key = ? AND at > ?").bind(key, now() - FAIL_WINDOW).first();
    if (row.n >= FAIL_LIMIT) return true;
  }
  return false;
}

async function noteFailure(env, keys) {
  for (const key of keys) await env.DB.prepare("INSERT INTO failures (key, at) VALUES (?, ?)").bind(key, now()).run();
  await env.DB.prepare("DELETE FROM failures WHERE at < ?").bind(now() - 86400).run();
}

async function newSession(env, accountId) {
  const token = b64(crypto.getRandomValues(new Uint8Array(32))).replace(/[+/=]/g, c => ({ "+": "-", "/": "_", "=": "" }[c]));
  await env.DB.prepare("DELETE FROM sessions WHERE expires < ?").bind(now()).run();
  await env.DB.prepare("INSERT INTO sessions (token_hash, account_id, expires) VALUES (?, ?, ?)")
    .bind(await sha256(token), accountId, now() + SESSION_DAYS * 86400).run();
  return token;
}

async function signedIn(request, env) {
  const match = (request.headers.get("Authorization") || "").match(/^Bearer ([A-Za-z0-9_-]{20,100})$/);
  if (!match) return null;
  const row = await env.DB.prepare("SELECT account_id FROM sessions WHERE token_hash = ? AND expires > ?")
    .bind(await sha256(match[1]), now()).first();
  return row ? row.account_id : null;
}

async function readBody(request) {
  if (!(request.headers.get("Content-Type") || "").startsWith("application/json")) return null;
  const text = await request.text();
  if (text.length > 4096) return null;
  try {
    const body = JSON.parse(text);
    return body && typeof body === "object" ? body : null;
  } catch { return null; }
}

// ---------- accounts ----------

async function account(request, env) {
  const body = await readBody(request);
  if (!body) return fail(400, "Bad request.");
  const email = String(body.email || "").trim().toLowerCase();
  const password = String(body.password || "");
  if (!EMAIL.test(email)) return fail(400, "Enter a valid email address.");
  if (password.length > 200) return fail(400, "That password is too long.");
  const ip = request.headers.get("CF-Connecting-IP") || "unknown";
  const keys = [`email:${email}`, `ip:${ip}`];
  if (await tooManyFailures(env, keys)) return fail(429, "Too many attempts. Try again in 15 minutes.");

  const existing = await env.DB.prepare("SELECT id, pass_hash, salt, iterations FROM accounts WHERE email = ?").bind(email).first();
  if (body.create === true && !existing) {
    if (password.length < 10) return fail(400, "Choose a password of at least 10 characters.");
    const salt = crypto.getRandomValues(new Uint8Array(16));
    const result = await env.DB.prepare("INSERT INTO accounts (email, pass_hash, salt, iterations, created) VALUES (?, ?, ?, ?, ?)")
      .bind(email, await hashPassword(password, salt, ITERATIONS), b64(salt), ITERATIONS, now()).run();
    return json({ token: await newSession(env, result.meta.last_row_id), created: true });
  }
  // Same answer whether the email is unknown or the password is wrong (and the same work, so the same time).
  const salt = existing ? unb64(existing.salt) : new Uint8Array(16);
  const hashed = await hashPassword(password, salt, existing ? existing.iterations : ITERATIONS);
  if (!existing || !sameText(hashed, existing.pass_hash)) {
    await noteFailure(env, keys);
    return fail(401, "That email and password don't match an account.");
  }
  return json({ token: await newSession(env, existing.id), created: false });
}

// ---------- hubs ----------

async function cloudflare(env, method, path, body) {
  const response = await fetch(`https://api.cloudflare.com/client/v4${path}`, {
    method, headers: { Authorization: `Bearer ${env.CF_API_TOKEN}`, "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || data.success === false) {
    throw new Error(`Cloudflare ${method} ${path.split("/").slice(0, 4).join("/")}: ${JSON.stringify(data.errors || response.status)}`);
  }
  return data.result;
}

let zoneId = "";
async function zone(env) {        // CF_ZONE_ID if set, otherwise looked up from DOMAIN once
  if (env.CF_ZONE_ID) return env.CF_ZONE_ID;
  if (!zoneId) {
    const zones = await cloudflare(env, "GET", `/zones?name=${encodeURIComponent(env.DOMAIN)}`);
    if (!zones.length) throw new Error(`No Cloudflare zone for ${env.DOMAIN}`);
    zoneId = zones[0].id;
  }
  return zoneId;
}

async function createTunnel(env, hubId, hostname) {
  if (env.DEV_FAKE_TUNNEL === "1") return { id: `dev-${hubId}`, token: "dev-token" };
  const account = `/accounts/${env.CF_ACCOUNT_ID}`;
  const tunnel = await cloudflare(env, "POST", `${account}/cfd_tunnel`, { name: `hub-${hubId}`, config_src: "cloudflare" });
  try {
    await cloudflare(env, "PUT", `${account}/cfd_tunnel/${tunnel.id}/configurations`, {
      config: { ingress: [{ hostname, service: "http://localhost:8382" }, { service: "http_status:404" }] },
    });
    await cloudflare(env, "POST", `/zones/${await zone(env)}/dns_records`, {
      type: "CNAME", name: hostname, content: `${tunnel.id}.cfargotunnel.com`, proxied: true, comment: "Home Inventory hub",
    });
  } catch (problem) {
    await cloudflare(env, "DELETE", `${account}/cfd_tunnel/${tunnel.id}`).catch(() => {});
    throw problem;
  }
  return tunnel;
}

async function tunnelToken(env, tunnelId) {
  if (env.DEV_FAKE_TUNNEL === "1") return "dev-token";
  return cloudflare(env, "GET", `/accounts/${env.CF_ACCOUNT_ID}/cfd_tunnel/${tunnelId}/token`);
}

const hubUrl = (env, slug) => `https://${slug}.${env.DOMAIN}`;

async function registerHub(request, env, accountId) {
  const body = await readBody(request);
  if (!body) return fail(400, "Bad request.");
  const hubId = String(body.hub_id || "");
  const slug = String(body.slug || "").trim().toLowerCase();
  const name = String(body.name || "").slice(0, 80);
  if (!/^[0-9a-f]{32}$/.test(hubId)) return fail(400, "Bad hub id.");

  let hub = await env.DB.prepare("SELECT account_id, slug, tunnel_id FROM hubs WHERE hub_id = ?").bind(hubId).first();
  if (hub && hub.account_id !== accountId) return fail(409, "This hub is linked to another account.");
  let token;
  if (!hub) {
    if (!SLUG.test(slug) || slug.includes("--") || RESERVED.has(slug)) {
      return fail(400, "Choose an address name of 3 to 30 letters, numbers or single dashes.");
    }
    if (await env.DB.prepare("SELECT 1 FROM hubs WHERE slug = ?").bind(slug).first()) return fail(409, "That address name is taken. Try another.");
    let tunnel;
    try {
      tunnel = await createTunnel(env, hubId, `${slug}.${env.DOMAIN}`);
    } catch (problem) {
      console.error(problem);
      return fail(502, "Couldn't set up the connection. Try again in a minute.");
    }
    await env.DB.prepare("INSERT INTO hubs (hub_id, account_id, slug, name, tunnel_id, created) VALUES (?, ?, ?, ?, ?, ?)")
      .bind(hubId, accountId, slug, name, tunnel.id, now()).run();
    hub = { slug, tunnel_id: tunnel.id };
    token = tunnel.token;
  } else if (name) {
    await env.DB.prepare("UPDATE hubs SET name = ? WHERE hub_id = ?").bind(name, hubId).run();
  }
  token = token || await tunnelToken(env, hub.tunnel_id);
  return json({
    hostname: `${hub.slug}.${env.DOMAIN}`, url: hubUrl(env, hub.slug), tunnel_token: token,
    sticker_base: `https://${env.DOMAIN}/i/${hub.slug}`,
  });
}

async function listHubs(env, accountId) {
  const { results } = await env.DB.prepare("SELECT hub_id, name, slug FROM hubs WHERE account_id = ? ORDER BY created").bind(accountId).all();
  return json({ hubs: results.map(h => ({ hub_id: h.hub_id, name: h.name, url: hubUrl(env, h.slug) })) });
}

// ---------- routing ----------

export default {
  async fetch(request, env) {
    const path = new URL(request.url).pathname;
    try {
      const sticker = path.match(/^\/i\/([a-z0-9-]{3,30})\/([0-9]{8})\/?$/i);
      if (sticker && request.method === "GET") {
        return new Response(null, { status: 302, headers: {
          Location: `${hubUrl(env, sticker[1].toLowerCase())}/items/${sticker[2]}/`, "Cache-Control": "no-store", "Referrer-Policy": "no-referrer" } });
      }
      if (path === "/api/account" && request.method === "POST") return await account(request, env);
      if (path === "/api/hubs") {
        const accountId = await signedIn(request, env);
        if (!accountId) return fail(401, "Sign in first.");
        if (request.method === "POST") return await registerHub(request, env, accountId);
        if (request.method === "GET") return await listHubs(env, accountId);
      }
      if (path === "/" && request.method === "GET") {
        return new Response("Home Inventory Cloud. Open your Home Inventory app to sign in.", { headers: { "Content-Type": "text/plain" } });
      }
      return fail(404, "Not found.");
    } catch (problem) {
      console.error(problem);
      return fail(500, "Something went wrong. Try again.");
    }
  },
};
