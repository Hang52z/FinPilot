from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.account.router import account
from app.agent.router import agent
from app.alerts.router import alerts
from app.auth.router import auth, limit_rate, require_user
from app.auth.service import Guards
from app.core import health
from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.forecast.router import forecast
from app.fundamentals.router import fundamentals
from app.market.router import market, watchlist
from app.notifications.router import notifications
from app.portfolio.router import portfolio
from app.reports.router import reports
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
            allow_credentials=True,  # the web app's refresh cookie (see auth/router.py)
            allow_methods=["*"],
            allow_headers=["*"],
        )
    install_error_handlers(app)
    app.state.guards = Guards(settings.rate_limit_per_minute)
    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(auth, prefix=API_PREFIX)
    # Everything else needs a signed-in user, within their request limit.
    signed_in = [Depends(require_user), Depends(limit_rate)]
    routers = (
        account,
        market,
        watchlist,
        fundamentals,
        valuation,
        forecast,
        strategies,
        portfolio,
        agent,
        alerts,
        reports,
        notifications,
    )
    for router in routers:
        app.include_router(router, prefix=API_PREFIX, dependencies=signed_in)
    return app


app = create_app()
