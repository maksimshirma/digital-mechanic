import logging
from typing import Protocol

from app.journal.alerts import AlertType, record_alert
from app.journal.recorder import Journal

logger = logging.getLogger(__name__)


class HookAlerts(Protocol):
    """Тревога `hook_denied`: хук отказал. Запись в журнал шагов подключает журнал сессии."""

    def hook_denied(self, text: str) -> None: ...


class LoggedAlerts:
    """Без журнала отказ хука остаётся только в логе бэкенда."""

    def hook_denied(self, text: str) -> None:
        logger.warning("отказ хука: %s", text)


class JournalAlerts:
    """Отказ хука пишется тревогой `hook_denied` в журнал сессии."""

    def __init__(self, journal: Journal) -> None:
        self._journal = journal

    def hook_denied(self, text: str) -> None:
        record_alert(self._journal, AlertType.HOOK_DENIED, text)
