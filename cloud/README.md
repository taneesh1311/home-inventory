# Home Inventory Cloud

The small service behind **Away from home**. It runs as a Cloudflare Worker with a D1 database and does four things:

| Endpoint | What it does |
|---|---|
| `POST /api/account` | Sign in, or create an account (`{email, password, create}`) and get a 30-day token. |
| `POST /api/hubs` | Link a hub to the account and choose its address name. Creates a Cloudflare Tunnel and `<name>.<DOMAIN>`, then returns the tunnel token. |
| `GET /api/hubs` | List the account's hubs (the phone app's **Sign in**). |
| `GET /i/<name>/<8 digits>` | Sticker links: redirects to `https://<name>.<DOMAIN>/items/<code>/`. |

The hub runs `cloudflared` with that tunnel token. The tunnel carries `https://<name>.<DOMAIN>` to `127.0.0.1:8382` on the hub. Inventory data never passes through this Worker and is never stored here. The database holds only accounts (PBKDF2 password hashes), sign-in tokens (hashed) and which address belongs to which hub.

## Deploying

You need a Cloudflare account and a domain on it (the product domain, e.g. `example.app`).

1. Copy `wrangler.toml` to `wrangler.local.toml` (ignored by git) and set `DOMAIN`, `CF_ACCOUNT_ID` and the route's `pattern` (the bare domain). Use `-c wrangler.local.toml` with every command below.
2. Create the database and put its id in `wrangler.toml`:
   ```
   npx wrangler d1 create home-inventory-cloud
   npx wrangler d1 execute home-inventory-cloud --remote --file schema.sql
   ```
3. Create an API token (Cloudflare dashboard → My Profile → API Tokens) with **Account → Cloudflare Tunnel → Edit** and **Zone → DNS → Edit** and **Zone → Zone → Read** for the domain, then:
   ```
   npx wrangler secret put CF_API_TOKEN
   npx wrangler deploy
   ```
4. Point hubs at it: add a GitHub Actions secret `INVENTORY_CLOUD_URL` = `https://<DOMAIN>` (CI writes it into `inventory_hub/cloud_url.txt` for the Windows, Mac and Docker builds; locally, create that file). A running hub can also be given the environment variable `INVENTORY_CLOUD_URL`. For the phone app, set `CLOUD` in `mobile/www/app.js` in your local build.

Until `INVENTORY_CLOUD_URL` is set, the hub's Away from home page says the feature isn't available yet.

## Trying it locally

```
cd cloud
npx wrangler d1 execute home-inventory-cloud-dev --env dev --local --file schema.sql
npx wrangler dev --env dev --port 8799
```

The `dev` environment fakes tunnel creation (`DEV_FAKE_TUNNEL=1`), so it needs no Cloudflare account. Start a hub with `INVENTORY_CLOUD_URL=http://127.0.0.1:8799` and turn on Away from home. Requests that `cloudflared` would carry can be sent straight to `127.0.0.1:8382` with `Host: <name>.hubs.localhost`.

## Security notes

- Passwords: PBKDF2-SHA256, 100,000 iterations, a random salt each. Sign-in tokens are stored only as SHA-256 hashes.
- After 10 failed sign-ins in 15 minutes for one email or one IP address, sign-in is refused. The answer is the same whether the email exists or not.
- Hubs register with a private key kept in their `hub.json`, not with the public hub id.
- The hub treats tunnel requests as remote. They never count as coming from the hub computer, they must use the hub's own address, and they can't change Away from home. Everyone still signs in to the hub with their own username and password.
