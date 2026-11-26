import logging
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.vehicles import VehicleCard
from app.db.checks import stored_result
from app.db.models import Check, DiagnosticSession
from app.rules.engine import PastCheck, ScenarioEngine

logger = logging.getLogger(__name__)


def fill_scenarios(
    factory: sessionmaker[Session], engine: ScenarioEngine, cards: list[VehicleCard]
) -> int:
    """Ставит сценарий проверкам без него; посчитанные не трогает. Возвращает число новых.

    Проверки каждого ТС идут по `checked_at`: следующая видит уже посчитанные прошлые.
    Поиска по руководствам нет, поэтому S20 не проверяется. Одна транзакция: ошибка
    откатывает всё и уходит выше, старт бэкенда останавливается.
    """
    by_vehicle = {card.vehicle_id: card for card in cards}
    with factory() as db:
        rows = db.execute(
            select(Check, DiagnosticSession.vehicle_id)
            .join(DiagnosticSession, Check.session_id == DiagnosticSession.id)
            .order_by(Check.checked_at, Check.id)
        )
        checks: dict[str, list[Check]] = defaultdict(list)
        for check, vehicle_id in rows:
            checks[vehicle_id].append(check)

        filled = 0
        for vehicle_id, ordered in checks.items():
            card = by_vehicle.get(vehicle_id)
            if card is None:
                if any(check.scenario_result is None for check in ordered):
                    logger.warning("ТС %s нет в реестре: сценарии не дозаполнены", vehicle_id)
                continue
            history: list[PastCheck] = []
            for check in ordered:
                result = stored_result(check)
                if result is None:
                    result = engine.decide(check.ml_response, card, history)
                    check.scenario = result.scenario
                    check.scenario_result = result.to_dict()
                    filled += 1
                history.insert(0, PastCheck(check.ml_response, result))
        db.commit()
        return filled
