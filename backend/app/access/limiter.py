import math
import time
from collections import defaultdict, deque
from collections.abc import Callable

WINDOW_S = 60.0
MAX_FAILURES = 5


class LoginLimiter:
    """Неверные попытки входа по IP за скользящую минуту; счётчик в памяти процесса.

    Удачный вход счётчик не сбрасывает. Отклонённая паузой попытка в счёт не идёт.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def retry_after(self, ip: str) -> int | None:
        """Секунд до следующей попытки; `None` — пауза не нужна."""
        failures = self._recent(ip)
        if len(failures) < MAX_FAILURES:
            return None
        return max(1, math.ceil(failures[0] + WINDOW_S - self._clock()))

    def record_failure(self, ip: str) -> None:
        self._recent(ip).append(self._clock())

    def _recent(self, ip: str) -> deque[float]:
        failures = self._failures[ip]
        while failures and failures[0] <= self._clock() - WINDOW_S:
            failures.popleft()
        if not failures:
            # Пустые очереди не копятся: ключ живёт, пока есть неверные попытки
            self._failures.pop(ip, None)
            return self._failures[ip]
        return failures
