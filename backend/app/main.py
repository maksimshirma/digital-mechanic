from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from app.adapters.registry import JsonVehicleRegistry
from app.config.errors import ConfigError, exit_with
from app.config.loader import load_config
from app.db.bootstrap import prepare_database
from app.db.history_import import import_history, load_vehicles
from app.logging_setup import add_request_logging, configure_logging

try:
    config = load_config()
    vehicles = load_vehicles(config.settings.vehicles_path)
except ConfigError as error:
    exit_with(error)

configure_logging(config.settings.log_level, config.settings.log_format)

api = APIRouter(prefix="/api")


@api.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    engine, session_factory = prepare_database(
        config.settings.database_url, config.settings.subscription_limit_usd
    )
    import_history(session_factory, vehicles)
    app.state.session_factory = session_factory
    app.state.registry = JsonVehicleRegistry(vehicles)
    yield
    engine.dispose()


app = FastAPI(title="Цифровой механик", lifespan=lifespan)
app.include_router(api)
add_request_logging(app)
