# Deployment guide (prepared, not executed)

Nothing in this guide has been deployed. No DNS, hosting, Vercel, Render, Atlas or Redis resources were created or modified, and `oneforyou.cc` is untouched. Each step below needs your explicit go-ahead.

## Why the current single-host idea is not enough

Wolf Capital needs four long-running roles: the API, a Dramatiq **worker**, exactly one **scheduler**, and the web frontend. Vercel hosts only the frontend; serverless functions cannot run workers or the scheduler. The Python side therefore needs a host with background workers.

## Target layout

| Role | Service | Plan (Dec 2026, verify current pricing) | Notes |
| --- | --- | --- | --- |
| Frontend | Vercel (Hobby/Pro) | Hobby is free but for personal, non-commercial use | Set `BACKEND_URL`, `API_TOKEN`, `SESSION_SECRET`, `APP_URL=https://<subdomain>.oneforyou.cc`. |
| API | Render web service | Starter instance | `uv run --no-sync uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT` |
| Worker | Render background worker | Starter instance | `uv run --no-sync dramatiq backend.app.jobs.worker --processes 1 --threads 2` |
| Scheduler | Render background worker | Starter instance | `uv run --no-sync python -m backend.app.jobs.scheduler` (Redis lease prevents duplicates) |
| Database | MongoDB Atlas | M0 free tier to start (replica set; ledger transactions work) | `MONGODB_URI=mongodb+srv://…` (production config requires SRV or TLS). |
| Queue/locks | Managed Redis (Render Key Value or Upstash) | Smallest paid tier with persistence | `REDIS_URL=rediss://…`, `REQUIRE_REDIS=true`. |
| Parquet history | Object storage (Cloudflare R2 / S3) | Pay-per-use | **Not yet implemented**: `ParquetLake` writes to a local directory. Until object storage is added, mount a persistent disk on the worker or treat Parquet as rebuildable cache (MongoDB remains authoritative). |

**Lowest-cost option**: a single small VPS running `docker compose up` (this repository's Compose file) behind Caddy for TLS, with Atlas M0 for the database. One machine, one bill; you manage OS updates and backups.

## Production environment checklist

- `ENVIRONMENT=production` (the app then refuses fixture data, non-TLS MongoDB, missing owner password hash and wildcard CORS).
- `API_TOKEN`, `SESSION_SECRET`, `OWNER_PASSWORD_HASH`: generate fresh values (`uv run python scripts/setup_env.py`); never reuse local ones.
- `CORS_ORIGINS=["https://<subdomain>.oneforyou.cc"]`, `APP_URL` identical origin.
- `JOB_BACKEND=dramatiq`, `REQUIRE_REDIS=true`.
- `SEC_USER_AGENT="WolfCapital <your contact email>"` to enable SEC fundamentals (SEC policy requires a contact).
- Optional: `COINGECKO_API_KEY`, AI provider key + model. Leave AI disabled until you approve the per-request costs.

## DNS (requires your approval)

Point a subdomain (for example `invest.oneforyou.cc`) at Vercel with a CNAME; keep the API on its Render URL or a second subdomain. Do not change the apex record of the existing website.

## Backups and recovery

- Atlas: enable continuous or scheduled snapshots (M10+), or on M0 run `mongodump` weekly to encrypted storage. Transactions, plans, decisions and the journal are the irreplaceable collections; market data can be re-fetched.
- Restore drill: `mongorestore` into a new database, point a staging API at it, open the portfolio summary and latest plan.
- Redis holds only queue state and leases; losing it loses at most in-flight jobs, which are re-dispatched from `job_executions` with the same idempotency key.

## Security notes

- Only the Next.js server holds `API_TOKEN`; browsers hold an HTTP-only, SameSite=Strict session cookie.
- The API rate-limits through Redis and fails closed in production when Redis is unavailable.
- Logs record error types, never provider bodies or credentials.
- Restrict Atlas network access to the Render egress addresses (or use private networking).

## Estimated running cost

Free Atlas M0 + three Render Starter services + small Redis is typically in the tens of US dollars per month; the single-VPS option is cheaper. Verify current provider pricing before committing — no paid resource has been created.
