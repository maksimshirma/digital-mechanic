from fastapi import APIRouter, FastAPI

from app.config.errors import ConfigError, exit_with
from app.config.settings import load_settings
from app.logging_setup import add_request_logging, configure_logging

try:
    settings = load_settings()
except ConfigError as error:
    exit_with(error)

configure_logging(settings.log_level, settings.log_format)

api = APIRouter(prefix="/api")


@api.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app = FastAPI(title="Цифровой механик")
app.include_router(api)
add_request_logging(app)
