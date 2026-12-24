"""Точка входу серверної частини ReserveWatch."""

from fastapi import FastAPI
from sqlalchemy import text

from app.dependencies import Database
from app.errors import register_error_handlers
from app.routers import accounts, activity, equipment, loads, measurements, sites
from app.schemas.common import ErrorResponse

API_PREFIX = "/api/v1"
ROUTERS = (
    accounts.auth_router,
    accounts.user_router,
    sites.router,
    equipment.source_router,
    equipment.device_router,
    loads.appliance_router,
    loads.profile_router,
    measurements.router,
    activity.outage_router,
    activity.session_router,
)


def create_app() -> FastAPI:
    """Створює застосунок і під'єднує маршрути та оброблювачі помилок."""
    app = FastAPI(
        title="ReserveWatch API",
        version="1.0.0",
        description="Програмна система для моніторингу резервних систем живлення",
    )
    register_error_handlers(app)
    for router in ROUTERS:
        app.include_router(router, prefix=API_PREFIX, responses={"4XX": {"model": ErrorResponse}})

    @app.get("/health", tags=["Стан сервера"], summary="Перевірити сервер і базу даних")
    def check_health(db: Database) -> dict[str, str]:
        db.execute(text("SELECT 1"))
        return {"status": "ok"}

    return app


app = create_app()
