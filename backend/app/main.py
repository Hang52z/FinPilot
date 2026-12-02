from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core import health
from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.forecast.router import forecast
from app.fundamentals.router import fundamentals
from app.market.router import market, watchlist
from app.strategies.router import strategies
from app.valuation.router import valuation

API_PREFIX = "/api/v1"
# In development the web app may run on any local port (Expo picks the next free one).
LOCAL_ORIGINS = r"^http://(localhost|127\.0\.0\.1)(:\d+)?$"


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="FinPilot API",
        docs_url=None if settings.env == "production" else "/docs",
        redoc_url=None,
    )
    local = LOCAL_ORIGINS if settings.env == "development" else None
    if settings.cors_origins or local:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_origin_regex=local,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    install_error_handlers(app)
    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(market, prefix=API_PREFIX)
    app.include_router(watchlist, prefix=API_PREFIX)
    app.include_router(fundamentals, prefix=API_PREFIX)
    app.include_router(valuation, prefix=API_PREFIX)
    app.include_router(forecast, prefix=API_PREFIX)
    app.include_router(strategies, prefix=API_PREFIX)
    return app


app = create_app()
