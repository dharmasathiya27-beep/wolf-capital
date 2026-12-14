import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo.errors import PyMongoError

from backend.app.api.intelligence import router as intelligence_router
from backend.app.api.routes import router
from backend.app.core.config import Settings, get_settings
from backend.app.core.security import RateGuard, RateLimitExceeded, RateLimitUnavailable
from backend.app.database.store import MongoStore, Store
from backend.app.integrations import MarketDataService
from backend.app.repositories.bootstrap import bootstrap
from backend.app.services.market import MarketRepository

logger = logging.getLogger(__name__)
bearer = HTTPBearer(auto_error=False)


def create_app(
    config: Settings | None = None,
    store: Store | None = None,
    provider: MarketDataService | None = None,
) -> FastAPI:
    config = config or get_settings()
    persistence = (
        store if store is not None else MongoStore(config.mongodb_uri, config.mongodb_database)
    )
    key = config.coingecko_api_key.get_secret_value() if config.coingecko_api_key else None
    market_provider = provider or MarketDataService(
        mode=config.market_data_mode, coingecko_api_key=key
    )
    rate = RateGuard(
        config.redis_url,
        strict=config.require_redis or config.environment == "production",
        testing=config.environment == "test",
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        if len(config.api_token.get_secret_value()) < 24:
            raise RuntimeError("Set API_TOKEN to a random value of at least 24 characters")
        try:
            await persistence.initialize()
            await bootstrap(persistence, config.owner_password_hash.get_secret_value())
            yield
        finally:
            await market_provider.aclose()
            await rate.close()
            await persistence.close()

    application = FastAPI(
        title="Wolf Capital",
        version="0.2.0",
        lifespan=lifespan,
        description="Private evidence-based research and portfolio accounting. No trade execution.",
    )
    application.state.settings = config
    application.state.store = persistence
    application.state.market = MarketRepository(market_provider, config.cache_ttl_seconds)
    application.state.rate = rate
    application.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    async def authenticate(
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> None:
        expected = config.api_token.get_secret_value()
        if (
            not expected
            or credentials is None
            or not secrets.compare_digest(credentials.credentials.encode(), expected.encode())
        ):
            raise HTTPException(
                401, "Valid API bearer token required", headers={"WWW-Authenticate": "Bearer"}
            )
        try:
            await rate.check("owner-api", config.api_requests_per_minute)
        except RateLimitExceeded as exc:
            raise HTTPException(
                429, "Request limit exceeded", headers={"Retry-After": "60"}
            ) from exc
        except RateLimitUnavailable as exc:
            raise HTTPException(503, "Request protection service unavailable") from exc

    application.include_router(router, dependencies=[Depends(authenticate)])
    application.include_router(
        intelligence_router, prefix="/api", dependencies=[Depends(authenticate)]
    )

    @application.get("/health", tags=["operations"])
    async def health() -> JSONResponse:
        try:
            await persistence.ping()
            return JSONResponse(
                {"status": "ok", "database": "connected", "database_engine": "mongodb"}
            )
        except PyMongoError:
            return JSONResponse(
                {"status": "unavailable", "database": "unavailable"}, status_code=503
            )

    @application.exception_handler(PyMongoError)
    async def database_error(request: object, exc: PyMongoError) -> JSONResponse:
        logger.error("database_request_failed", extra={"error_type": type(exc).__name__})
        return JSONResponse(
            {
                "detail": "Database unavailable or write conflict. Retry safely using "
                "the same idempotency key."
            },
            status_code=503,
        )

    return application


app = create_app()
