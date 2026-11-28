"""Поддельные адаптеры и контекст инструментов агента для тестов."""

import json
from datetime import UTC, datetime

import yaml

from app.adapters.assembly import Adapters
from app.adapters.parts import StubPartsSupplier
from app.adapters.result import Failure, FailureScenario, Ok
from app.agent.search import FigureRef, Passage, UnavailableSearch
from app.agent.tools import ToolContext
from app.config.limits import LimitsConfig
from app.config.loader import CONFIG_DIR
from app.config.texts import load_texts
from app.config.ticket_template import TicketTemplate
from app.db.history_import import RecordedCheck
from app.db.sessions import create_session
from app.rules.engine import ScenarioEngine
from tests.rules_fixtures import DIESEL_236, repository_rules

CAR = DIESEL_236.vehicle_id
LIMITS = LimitsConfig.model_validate(
    {
        "period": "day",
        "timezone": "Europe/Moscow",
        "ml_call_price": "0.01",
        "warning_share": "0.8",
        "llm_price": {
            "input_per_1m": "1.00",
            "output_per_1m": "5.00",
            "cached_input_per_1m": "0.10",
        },
    }
)

# Шаблон заявки из репозитория, как в рабочей конфигурации
TICKET_TEMPLATE = TicketTemplate.model_validate(
    yaml.safe_load((CONFIG_DIR / "ticket-template.yaml").read_text(encoding="utf-8"))
)
ENGINE = ScenarioEngine(*repository_rules())


def ml_body(session_id: str = "S-0005", **changes) -> dict:
    return {
        "vehicle_id": CAR,
        "session_id": session_id,
        "status": "anomaly",
        "anomaly_type": "F08",
        "anomaly_title": "Жёсткая работа",
        "anomaly_score": 0.76,
        "confidence": 0.73,
        "signal_quality": "good",
        "description": "Пример",
        "model_version": "mock-v1",
        **changes,
    }


class FakeMl:
    def __init__(self, outcome) -> None:
        self.outcome = outcome
        self.calls = 0

    async def diagnose(self, vehicle_id: str, session_id: str):
        self.calls += 1
        return self.outcome


class FakePost:
    def __init__(self, session_id: str | None = "S-0005") -> None:
        self.session_id = session_id
        self.used = 0

    def issue(self, vehicle_id: str):
        if self.session_id is None:
            return None
        return RecordedCheck(
            session_id=self.session_id, checked_at=datetime.now(UTC), status="anomaly"
        )

    def mark_used(self, vehicle_id: str) -> None:
        self.used += 1


class FakeSearch:
    available = True

    def __init__(
        self, passages: list[Passage] | None = None, figures: list[FigureRef] | None = None
    ) -> None:
        self.passages = passages if passages is not None else [Passage("ЯМЗ-236М2", 12, "текст")]
        self.found_figures = figures or []
        self.queries: list[tuple[str, str]] = []
        self.documents_asked: list[str | None] = []
        self.preferred_pages: list[frozenset] = []

    def documents(self, engine_model: str) -> list[str]:
        return ["ЯМЗ-236М2", "ЯМЗ-236М2 РК"]

    def search(self, engine_model: str, query: str, document: str | None = None) -> list[Passage]:
        self.queries.append((engine_model, query))
        self.documents_asked.append(document)
        return self.passages

    def figures(
        self,
        engine_model: str,
        query: str,
        document: str | None = None,
        prefer_pages=(),
    ):
        self.queries.append((engine_model, query))
        self.preferred_pages.append(frozenset(prefer_pages))
        return self.found_figures


def ok(**changes) -> Ok:
    return Ok(ml_body(**changes))


def failure() -> Failure:
    return Failure(FailureScenario.ML_UNAVAILABLE, "ML недоступен")


class FakeRegistry:
    def card(self, vehicle_id: str):
        return DIESEL_236 if vehicle_id == CAR else None

    def vehicles(self):
        return [DIESEL_236]


def make_adapters(ml_outcome=None, post=None) -> Adapters:
    return Adapters(
        ml=FakeMl(ml_outcome or ok()),
        toir=None,  # у инструментов агента доступа к ТОиР нет
        registry=FakeRegistry(),
        post=post or FakePost(),
        parts=StubPartsSupplier(),
    )


def make_context(factory, ml_outcome=None, post=None, search=None) -> ToolContext:
    with factory() as db:
        session_id = create_session(db, CAR).id
    texts, errors = load_texts()
    assert not errors
    return ToolContext(
        session_factory=factory,
        session_id=session_id,
        card=DIESEL_236,
        adapters=make_adapters(ml_outcome, post),
        engine=ENGINE,
        search=search or UnavailableSearch(),
        texts=texts,
        ticket_template=TICKET_TEMPLATE,
    )


def parse(text: str) -> dict:
    return json.loads(text)


def tool_call(call_id: str, name: str, **args) -> dict:
    """Вызов инструмента в формате ответа модели."""
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)},
    }


class ScriptedLlm:
    """Отвечает по очереди; запросы копятся в `requests` как (сообщения, инструменты)."""

    def __init__(self, *replies: dict) -> None:
        self._replies = list(replies)
        self.requests: list[tuple[list[dict], list[dict] | None]] = []

    async def complete(self, messages, tools):
        from app.llm.types import LlmReply, Usage

        self.requests.append((list(messages), tools))
        message = self._replies.pop(0) if len(self._replies) > 1 else self._replies[0]
        return LlmReply(message=message, usage=Usage(prompt_tokens=10), model="fake")


def say(text: str) -> dict:
    return {"role": "assistant", "content": text}


def calls(*tool_calls: dict) -> dict:
    return {"role": "assistant", "content": None, "tool_calls": list(tool_calls)}


VERDICT_JSON = json.dumps(
    {
        "signs": ["Жёсткая работа"],
        "causes": ["Топливоподача"],
        "risks": ["Износ"],
        "usage": ["Ехать можно"],
        "repair": ["Проверить форсунки"],
        "sources": [{"document": "ЯМЗ-236М2", "page": 12}],
        "limitations": [],
    },
    ensure_ascii=False,
)


NORMAL_JSON = json.dumps(
    {"recommendations": ["Эксплуатация разрешена"], "limitations": [], "sources": []},
    ensure_ascii=False,
)


def button_script(final: str = VERDICT_JSON) -> list[dict]:
    """Ответы модели на кнопку: диагностика, поиск, финальный вердикт."""
    return [
        calls(tool_call("c1", "run_diagnostics")),
        calls(tool_call("c2", "search_manual", query="F08")),
        say(final),
    ]


def add_stand_photo(db, session, uploads_dir) -> None:
    """Фото стенда в сессии: без него кнопка агента отвечает 409."""
    from app.db.models import PhotoKind
    from app.db.photos import save_photo

    save_photo(db, session, PhotoKind.STAND, b"jpeg", "stand.jpg", uploads_dir)
