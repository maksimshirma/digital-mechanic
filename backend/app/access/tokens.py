import base64
import binascii
import enum
import hashlib
import hmac
import json
import time
from collections.abc import Callable

COOKIE_NAME = "dm_access"
COOKIE_MAX_AGE_S = 7 * 24 * 3600


class Role(enum.StrEnum):
    MECHANIC = "mechanic"
    CHIEF = "chief"


class AccessCodes:
    """Коды доступа и подписанные cookie с ролью; на сервере ничего не хранится.

    Ключ подписи — хэш от обоих кодов: смена любого кода и перезапуск делают все cookie
    недействительными.
    """

    def __init__(
        self, access_code: str, chief_code: str, clock: Callable[[], float] = time.time
    ) -> None:
        self._codes = ((Role.MECHANIC, access_code), (Role.CHIEF, chief_code))
        self._key = hashlib.sha256(f"{access_code}\0{chief_code}".encode()).digest()
        self._clock = clock

    def role_for_code(self, code: str) -> Role | None:
        found = None
        for role, expected in self._codes:
            # Оба кода сравниваются всегда: время ответа не выдаёт, какой код ближе
            if hmac.compare_digest(code.encode(), expected.encode()):
                found = role
        return found

    def issue(self, role: Role) -> str:
        payload = json.dumps({"role": role.value, "issued_at": int(self._clock())})
        body = base64.urlsafe_b64encode(payload.encode()).decode()
        return f"{body}.{self._sign(body)}"

    def verify(self, token: str | None) -> Role | None:
        if not token or "." not in token:
            return None
        body, signature = token.rsplit(".", 1)
        if not hmac.compare_digest(signature, self._sign(body)):
            return None
        try:
            payload = json.loads(base64.urlsafe_b64decode(body))
            role = Role(payload["role"])
            issued_at = int(payload["issued_at"])
        except (binascii.Error, ValueError, KeyError, TypeError):
            return None
        if self._clock() - issued_at > COOKIE_MAX_AGE_S:
            return None
        return role

    def _sign(self, body: str) -> str:
        return hmac.new(self._key, body.encode(), hashlib.sha256).hexdigest()
