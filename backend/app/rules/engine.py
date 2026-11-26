import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from app.adapters.result import Failure
from app.adapters.vehicles import VehicleCard
from app.config.fleet_groups import FleetGroupsConfig
from app.config.scenarios import Levels, ScenariosConfig
from app.rules.result import ScenarioResult, TicketMode, Urgency

Level = Literal["low", "medium", "high"]
LEVELS: tuple[Level, ...] = ("low", "medium", "high")

CHECK_FAILED = "S30"
# Не дефект: модель не уверена (S14) или код не подходит к двигателю (S19)
NOT_DEFECTS = frozenset({"S14", "S19"})

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PastCheck:
    """Прошлая проверка ТС: ответ ML и сохранённый результат (None — ещё не посчитан)."""

    ml_response: dict
    result: ScenarioResult | None

    def is_valid(self) -> bool:
        """Валидна любая проверка, кроме `check_failed` и S19."""
        if self.ml_response.get("status") == "check_failed":
            return False
        return self.result is None or self.result.scenario != "S19"

    def is_defect(self) -> bool:
        """Дефект — `anomaly`, кроме S14 и S19; ещё не посчитанная `anomaly` — дефект."""
        if self.ml_response.get("status") != "anomaly":
            return False
        return self.result is None or self.result.scenario not in NOT_DEFECTS


# (модель двигателя, название неисправности) -> есть ли данные в руководствах двигателя
ManualSearch = Callable[[str, str], bool]


def level_of(value: float, levels: Levels) -> Level:
    """Ступень значения; нижняя граница входит в ступень."""
    if value >= levels.high:
        return "high"
    if value >= levels.medium:
        return "medium"
    return "low"


def _lower(level: Level) -> Level:
    return LEVELS[max(LEVELS.index(level) - 1, 0)]


class ScenarioEngine:
    """Выбор сценария по ответу ML, карточке ТС и истории; без ввода-вывода, кроме поиска."""

    def __init__(self, rules: ScenariosConfig, groups: FleetGroupsConfig) -> None:
        self._rules = rules
        self._groups = groups

    def decide(
        self,
        outcome: dict | Failure,
        card: VehicleCard,
        history: list[PastCheck],
        search: ManualSearch | None = None,
    ) -> ScenarioResult:
        """`outcome` — ответ ML по контракту или сбой S40–S44; `history` — новые сверху."""
        if isinstance(outcome, Failure):
            return self._plain(outcome.scenario.value)
        if outcome["status"] == "check_failed":
            return self._plain(CHECK_FAILED)
        valid = [past for past in history if past.is_valid()]
        if outcome["status"] == "normal":
            # Окно — последние M валидных проверок вместе с текущей
            window = valid[: self._groups.window - 1]
            return self._plain("S02" if any(past.is_defect() for past in window) else "S00")
        return self._anomaly(outcome, card, valid, search)

    def _anomaly(
        self,
        response: dict,
        card: VehicleCard,
        valid: list[PastCheck],
        search: ManualSearch | None,
    ) -> ScenarioResult:
        thresholds = self._rules.thresholds
        confidence = level_of(response["confidence"], thresholds.confidence)
        score = level_of(response["anomaly_score"], thresholds.score)
        modifiers: list[str] = []
        if response["signal_quality"] == "warning":
            confidence = _lower(confidence)
            modifiers.append("S15")
        base = self._base(confidence, score)
        code = response["anomaly_type"]
        allowed_fuels = self._rules.fuel_codes.get(code)
        if allowed_fuels is not None and card.fuel not in allowed_fuels:
            modifiers.append("S19")
        if code in self._rules.critical_codes:
            # При любой уверенности, в том числе после понижения до низкой
            modifiers.append("S16")
        if base != "S14" and "S19" not in modifiers:
            previous = valid[0] if valid else None
            if previous and previous.is_defect() and previous.ml_response["anomaly_type"] == code:
                modifiers.append("S17")
            if search is not None and not self._has_manual_data(search, card, response):
                modifiers.append("S20")
        return self._combine(base, modifiers, score)

    @staticmethod
    def _has_manual_data(search: ManualSearch, card: VehicleCard, response: dict) -> bool:
        """Сбой поиска — не «данных нет»: S20 не применяется, сбой пишется в лог."""
        try:
            return search(card.engine_model, response["anomaly_title"])
        except Exception:
            logger.exception(
                "поиск для S20 не удался: %s, %s", card.engine_model, response["anomaly_title"]
            )
            return True

    @staticmethod
    def _base(confidence: Level, score: Level) -> str:
        if confidence == "low":
            return "S14"
        if confidence == "medium":
            return "S13"
        # S12 (высокая уверенность, низкий score) не реализуется: ближе всего S13
        return {"high": "S10", "medium": "S11", "low": "S13"}[score]

    def _plain(self, scenario: str) -> ScenarioResult:
        return self._combine(scenario, [], None)

    def _combine(self, base: str, modifiers: list[str], score: Level | None) -> ScenarioResult:
        rules = self._rules
        ordered = tuple(m for m in rules.precedence if m in modifiers)
        # Модификатор «по итогу» (S15) меняет выбор базового, но главным не становится
        leading = [m for m in ordered if not self._transparent(m)]
        main = leading[0] if leading else base

        ticket = self._ticket(main, base, ordered)
        urgency = None if ticket == "none" else self._urgency(base, ordered, score)
        involved = (*ordered, base)
        warning = next(
            (
                rules.scenarios[s].ticket_warning
                for s in involved
                if rules.scenarios[s].ticket_warning
            ),
            None,
        )
        return ScenarioResult(
            scenario=main,
            base=base,
            modifiers=ordered,
            action=rules.scenarios[main].action,
            ticket=ticket,
            urgency=urgency,
            notify_chief=any(rules.scenarios[s].notify_chief for s in involved),
            ticket_warning=warning if ticket == "offer_with_warning" else None,
        )

    def _transparent(self, scenario: str) -> bool:
        params = self._rules.scenarios[scenario]
        return params.ticket == "by_result" and params.urgency == "by_result"

    def _ticket(self, main: str, base: str, modifiers: tuple[str, ...]) -> TicketMode:
        scenarios = self._rules.scenarios
        mode = scenarios[main].ticket
        if mode == "by_result":
            mode = scenarios[base].ticket
        if mode == "by_result":
            return "none"
        # Самый осторожный из применённых: предупреждение одного переходит на итог
        if mode == "offer" and any(
            scenarios[s].ticket == "offer_with_warning" for s in (*modifiers, base)
        ):
            return "offer_with_warning"
        return mode

    def _urgency(
        self, base: str, modifiers: tuple[str, ...], score: Level | None
    ) -> Urgency | None:
        scenarios = self._rules.scenarios
        found: list[Level] = []
        bump = False
        for scenario in (*modifiers, base):
            value = scenarios[scenario].urgency
            if value == "bump":
                bump = True
            elif value == "by_score" and score is not None:
                found.append(score)
            elif value in LEVELS:
                found.append(value)
        if not found:
            return None
        top = max(found, key=LEVELS.index)
        if bump:
            top = LEVELS[min(LEVELS.index(top) + 1, len(LEVELS) - 1)]
        return top
