# Local operations

## Configuration and secret rotation

Run `uv run python scripts/setup_env.py` to create missing private configuration files. Existing files are preserved. The generated token is a random URL-safe string and the files are created with mode `0600`. If you edit credentials manually, keep `API_TOKEN` identical in root `.env` and `frontend/.env.local`, then restart both processes. Compose reads its frontend token directly from root `.env`.

Do not prefix secrets with `NEXT_PUBLIC_`. Next.js server requests use the token; browser code must not import it. Keep the frontend bound to localhost until real user authentication and session protection are implemented.

The included Compose services use development PostgreSQL credentials. Stronger credentials, TLS, deployment-specific origin rules, network access controls and user sessions are required before deployment beyond a trusted local machine.

## Database migrations

With PostgreSQL running and `.env` configured:

```sh
uv run alembic current
uv run alembic upgrade head
```

Compose applies migrations before starting the API. Schema changes should always have an Alembic revision; do not replace migrations with production `create_all` calls. Test an upgrade against a disposable copy before applying future schema changes to a database containing personal data.

## Backups

Create a custom-format database dump without exposing its password in command arguments:

```sh
umask 077
mkdir -p data/backups
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > data/backups/wolfcapital.dump
```

For a local PostgreSQL installation, use `pg_dump` with a configured `.pgpass` file or another appropriate secret mechanism. Keep backup copies encrypted and away from the source repository. The `data` directory is ignored by Git; this is not a substitute for secure storage.

Verify restoration into an **empty, separate test database**. With the Compose PostgreSQL service running, the following creates a new database named `wolfcapital_restore_check`; choose another name if it already exists:

```sh
docker compose exec -T postgres sh -c 'createdb -U "$POSTGRES_USER" wolfcapital_restore_check'
docker compose exec -T postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d wolfcapital_restore_check --no-owner --no-acl' < data/backups/wolfcapital.dump
```

Point a separate backend configuration at the restored database and check watchlists, settings, goals and migration version. The restore instructions intentionally do not drop or replace an existing database. Back up again before schema upgrades.

## Provider outages and fixtures

`MARKET_DATA_MODE=live` contacts the configured live providers. Failed requests produce provider errors or freshness warnings. Check connectivity, authentication and provider quota before retrying; repeated retries can worsen a rate limit. Never switch to fixtures invisibly.

For an offline demonstration, explicitly set `MARKET_DATA_MODE=fixture` and restart the backend. Synthetic observations are development examples, not current prices. Switch back to `live` and restart before conducting research.

## Quality and dependency checks

```sh
bash scripts/check.sh
```

Use a disposable PostgreSQL database with `WOLF_TEST_DATABASE_URL` for integration tests. The tests use an isolated schema and clean it up afterward. Normal unit tests do not make live market API calls. Production frontend builds test compilation and type checking, not live provider access.

Review Python and npm dependency updates against the lockfiles. When vulnerability scanners are available, run them from the correct project context:

```sh
uv export --frozen --no-dev --no-emit-project --format requirements.txt --output-file /tmp/wolf-capital-audit.txt
uv run pip-audit --require-hashes -r /tmp/wolf-capital-audit.txt
npm --prefix frontend audit
```

Scanner findings need dependency-specific investigation; do not apply automatic breaking upgrades without testing. The scanners contact advisory services and are separate from deterministic unit tests.

The export is derived from `uv.lock`. `pip-audit` consumes the pinned requirements file using its [documented hash-checked requirements mode](https://github.com/pypa/pip-audit#examples).

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Compose says `API_TOKEN` is required | Run the setup script and confirm `.env` is in the repository root. |
| API reports database unavailable | Start PostgreSQL, verify `DATABASE_URL`, run migrations and inspect database logs. |
| Frontend shows unauthorized/backend errors | Match the tokens in the two local env files, verify `BACKEND_URL` and restart Next.js. |
| Chart cannot load live prices | Inspect the provider error, connectivity, quota and optional CoinGecko key. |
| A metric is shown as unavailable | The provider did not supply a validated value; missing data is not a zero. |
| Port is already in use | Stop the conflicting process or update both published ports and matching URLs. |
| Database credentials changed but login fails | PostgreSQL initialization variables apply only to a new data volume; update the existing database credentials explicitly. |
