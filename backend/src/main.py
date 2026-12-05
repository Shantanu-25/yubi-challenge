"""FastAPI application entrypoint for APMS."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api import routes_clients, routes_governance, routes_health, routes_market, routes_simulations
from config import get_settings
from database.session import get_session_factory, init_db
from simulation.seeder import seed_reference_data
from utils.exceptions import APMSError
from utils.logging import configure_logging


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    init_db()
    db = get_session_factory()()
    try:
        seed_reference_data(db)
        db.commit()
    finally:
        db.close()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Autonomous Portfolio Management System (APMS)",
        version="0.1.0",
        description="Deterministic multi-agent portfolio management and compliance platform.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(APMSError)
    async def apms_error_handler(_request: Request, exc: APMSError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error_code": exc.error_code,
                "message": exc.message,
                "details": exc.details,
            },
        )

    prefix = "/api/v1"
    app.include_router(routes_health.router, prefix=prefix)
    app.include_router(routes_clients.router, prefix=prefix)
    app.include_router(routes_market.router, prefix=prefix)
    app.include_router(routes_simulations.router, prefix=prefix)
    app.include_router(routes_governance.router, prefix=prefix)
    return app


app = create_app()
