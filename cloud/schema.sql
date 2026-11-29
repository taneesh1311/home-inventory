-- Home Inventory Cloud (Cloudflare D1). Holds accounts and which hub address belongs to whom.
-- No inventory data is ever stored here.
CREATE TABLE IF NOT EXISTS accounts (
  id INTEGER PRIMARY KEY,
  email TEXT NOT NULL UNIQUE,
  pass_hash TEXT NOT NULL,          -- PBKDF2-SHA256, base64
  salt TEXT NOT NULL,               -- base64
  iterations INTEGER NOT NULL,
  created INTEGER NOT NULL          -- unix seconds
);

CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,      -- SHA-256 of the bearer token; the token itself is never stored
  account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
  expires INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS hubs (
  hub_id TEXT PRIMARY KEY,          -- the hub's own id (hub.json)
  account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
  slug TEXT NOT NULL UNIQUE,        -- <slug>.<domain>
  name TEXT NOT NULL DEFAULT '',
  tunnel_id TEXT NOT NULL,
  created INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS failures (
  key TEXT NOT NULL,                -- "email:<address>" or "ip:<address>"
  at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS failures_key ON failures(key, at);
CREATE INDEX IF NOT EXISTS sessions_account ON sessions(account_id);
