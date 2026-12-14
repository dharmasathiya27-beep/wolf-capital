# Architecture

Wolf Capital is a modular monorepo for a single trusted local user. Phase 1 establishes the data path and persistence needed for later research and accounting features.

```mermaid
flowchart LR
    B[Browser] --> N[Next.js dashboard and server routes]
    N -->|Server-only Bearer token| A[FastAPI routes]
    A --> S[Market services]
    A --> G[Deterministic goal analytics]
    A --> R
    S --> R[SQLAlchemy persistence]
    R --> P[(PostgreSQL 16)]
    S --> M[Market provider interface]
    M --> Y[Yahoo Finance via yfinance]
    M --> C[CoinGecko]
    M --> F[Explicit synthetic fixture provider]
    L[Alembic migrations] --> P
```

The browser never receives the backend token. Next.js server routes read `BACKEND_URL` and `API_TOKEN` at runtime and proxy supported application requests. The backend independently authenticates protected `/api` routes and validates input using Pydantic. `/health` performs a database readiness query without exposing secrets.

## Responsibilities

| Area | Responsibility |
| --- | --- |
| `backend/app/api` | HTTP contracts, dependencies, request validation, asset/settings/watchlist/goal database queries and dashboard assembly. |
| `backend/app/core` | Environment configuration and shared application controls. |
| `backend/app/database` | Engine and session lifecycle. |
| `backend/app/models` | Persistent SQLAlchemy entities and database constraints. |
| `backend/app/schemas` | Validated API input and output. |
| `backend/app/analytics` | Deterministic goal scenarios and explicit GBP/GBX/observed-FX conversion helpers. |
| `backend/app/repositories` | Idempotent application bootstrap of supported assets, preferences and initial goals. |
| `backend/app/services` | Market snapshot persistence, cache freshness and historical observation upserts. |
| `backend/app/integrations` | Provider interface, live adapters and explicit fixtures. |
| `backend/tests` | Deterministic financial/API/provider tests and optional PostgreSQL integration. |
| `frontend/app`, `frontend/components`, `frontend/lib` | Responsive dashboard, charts, forms and server-to-backend access. |
| `scripts` | Configuration setup and local verification commands. |
| `docs` | Architecture, calculations, provider policy, operations and remaining phases. |

Database migrations version the schema. Persisted state includes asset definitions, watchlist membership, investment settings, goals and stored market observations. Monetary settings use decimal database types. Source timestamps and provider names travel with market data; missing metrics are nullable rather than zero-filled.

## Data boundaries

Price observations retain their quote currency. A GBP goal does not convert USD stock quotes or GBX observations into an actual portfolio value. That requires the transaction ledger, corporate actions and historical FX accounting planned for Phase 3.

Live mode is the default. Fixture mode is an explicit environment setting for development and demonstrations. A live provider failure is reported to the caller, rather than being replaced with made-up prices. Price charts and metrics expose source/freshness information so users can distinguish observations from examples.

Goal services perform deterministic calculations using editable hypothetical opening balances and contribution assumptions. They are independent of the market connectors. The dashboard's planning figures do not assert the existence of holdings.

## Deployment boundary

Compose publishes PostgreSQL, FastAPI and Next.js only on the host loopback interface. Its PostgreSQL health check gates backend startup, migration runs before API serving, and the API health check gates frontend startup. This follows [Compose dependency health semantics](https://docs.docker.com/compose/how-tos/startup-order/).

The shared token is a local API access control. Anyone who can reach the frontend can use its authenticated proxy, so the frontend must remain private until a user authentication design is implemented. Do not expose these services through a public tunnel, reverse proxy or non-loopback bind as a substitute for that work.

## Extension points

New providers implement the market interface and map their own responses into the shared validated schemas. Analytics should consume those schemas or persisted observations rather than provider-specific payloads. Deterministic analytics remain separate from later AI explanations. A future transaction ledger will become the authoritative source for holdings; manually edited goal balances will not become a ledger.

Dagster, AI adapters, analytical stores and screeners will be introduced when their phase has a working end-to-end feature and meaningful tests. Empty stubs are not advertised as functioning integrations.
