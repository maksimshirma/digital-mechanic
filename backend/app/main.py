from fastapi import APIRouter, FastAPI

from app.config.errors import ConfigError, exit_with
from app.config.loader import load_config
from app.logging_setup import add_request_logging, configure_logging

try:
    config = load_config()
except ConfigError as error:
    exit_with(error)

configure_logging(config.settings.log_level, config.settings.log_format)

api = APIRouter(prefix="/api")


@api.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app = FastAPI(title="Цифровой механик")
app.include_router(api)
add_request_logging(app)
