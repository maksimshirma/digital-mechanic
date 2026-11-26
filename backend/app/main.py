from fastapi import APIRouter, FastAPI

from app.logging_setup import add_request_logging, configure_logging

configure_logging()

api = APIRouter(prefix="/api")


@api.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app = FastAPI(title="Цифровой механик")
app.include_router(api)
add_request_logging(app)
