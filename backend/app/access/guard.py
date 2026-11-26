from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app.access.tokens import COOKIE_NAME, Role


def require_access(request: Request) -> Role:
    """Роль по cookie; без неё или с недействительной — 401."""
    role = request.app.state.access.verify(request.cookies.get(COOKIE_NAME))
    if role is None:
        raise HTTPException(401, "Нужен код доступа")
    return role


def require_chief(role: Annotated[Role, Depends(require_access)]) -> Role:
    if role is not Role.CHIEF:
        raise HTTPException(403, "Нужен код главного механика")
    return role
