from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from app.access.guard import require_access
from app.access.tokens import COOKIE_MAX_AGE_S, COOKIE_NAME, Role

# Без cookie открыты только эти пути (вместе с /api/health)
router = APIRouter(prefix="/auth", tags=["auth"])


def client_ip(request: Request) -> str:
    """Первый адрес `X-Forwarded-For`, без заголовка — адрес соединения.

    За nginx и туннелем адрес соединения общий; заголовок подделывается, и пауза обходится —
    для минимальной защиты это принято.
    """
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else "unknown"


class LoginRequest(BaseModel):
    code: str


@router.post("/login", status_code=204)
def login(body: LoginRequest, request: Request, response: Response) -> None:
    ip = client_ip(request)
    limiter = request.app.state.login_limiter
    wait = limiter.retry_after(ip)
    if wait is not None:
        raise HTTPException(
            429, "Слишком много попыток, подождите", headers={"Retry-After": str(wait)}
        )
    codes = request.app.state.access
    role = codes.role_for_code(body.code)
    if role is None:
        limiter.record_failure(ip)
        raise HTTPException(401, "Неверный код")
    response.set_cookie(
        COOKIE_NAME,
        codes.issue(role),
        max_age=COOKIE_MAX_AGE_S,
        httponly=True,
        secure=True,
        samesite="lax",
    )


@router.post("/logout", status_code=204)
def logout(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, httponly=True, secure=True, samesite="lax")


@router.get("/me")
def me(role: Annotated[Role, Depends(require_access)]) -> dict[str, str]:
    return {"role": role.value}
