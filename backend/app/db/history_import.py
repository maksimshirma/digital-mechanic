import json
from collections.abc import Callable
from pathlib import Path

from pydantic import AwareDatetime, BaseModel, ConfigDict, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config.errors import ConfigError, format_validation_error
from app.db.bootstrap import DEFAULT_SUBSCRIBER_ID
from app.db.models import Check, DiagnosticSession, SessionSource, SessionStatus

# (ответ ML проверки, ответы ML прошлых проверок этого ТС по порядку) -> сценарий или None
ScenarioFn = Callable[[dict, list[dict]], str | None]


def no_scenario(check: dict, history: list[dict]) -> str | None:
    """Пока движка сценариев нет, импортированные проверки идут без сценария."""
    return None


class RecordedCheck(BaseModel):
    # Остальные поля — ответ ML по контракту, хранятся как есть
    model_config = ConfigDict(extra="allow")

    session_id: str
    checked_at: AwareDatetime
    status: str

    def ml_response(self) -> dict:
        return self.model_dump(mode="json", exclude={"checked_at"})


class RecordedVehicle(BaseModel):
    model_config = ConfigDict(extra="ignore")

    vehicle_id: str
    sessions: list[RecordedCheck]


class VehiclesFile(BaseModel):
    model_config = ConfigDict(extra="ignore")

    vehicles: list[RecordedVehicle]


def load_vehicles(path: Path) -> list[RecordedVehicle]:
    """Читает vehicles.json; ошибка — ConfigError с файлом и полем."""
    source = path.name
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ConfigError([f"{source}: не удалось прочитать — {error}"]) from None
    try:
        return VehiclesFile.model_validate(raw).vehicles
    except ValidationError as error:
        raise ConfigError(list(format_validation_error(source, error))) from None


def _already_imported(session: Session) -> bool:
    found = session.scalar(
        select(DiagnosticSession.id)
        .where(DiagnosticSession.source == SessionSource.IMPORT)
        .limit(1)
    )
    return found is not None


def import_history(
    factory: sessionmaker[Session],
    vehicles: list[RecordedVehicle],
    scenario_for: ScenarioFn = no_scenario,
) -> int:
    """Однократно переносит записанные проверки, кроме последней у каждого ТС, в историю.

    Каждая проверка — отдельная completed-сессия `import` подписчика по умолчанию без
    черновика, заявки и журнала, то есть без расходов. Возвращает число созданных сессий.
    """
    with factory() as session:
        if _already_imported(session):
            return 0
        created = 0
        for vehicle in vehicles:
            ordered = sorted(vehicle.sessions, key=lambda recorded: recorded.checked_at)
            history: list[dict] = []
            for recorded in ordered[:-1]:
                response = recorded.ml_response()
                imported = DiagnosticSession(
                    vehicle_id=vehicle.vehicle_id,
                    subscriber_id=DEFAULT_SUBSCRIBER_ID,
                    status=SessionStatus.COMPLETED,
                    source=SessionSource.IMPORT,
                    created_at=recorded.checked_at,
                    completed_at=recorded.checked_at,
                )
                session.add(imported)
                session.flush()
                session.add(
                    Check(
                        session_id=imported.id,
                        ml_session_id=recorded.session_id,
                        ml_response=response,
                        scenario=scenario_for(response, list(history)),
                        checked_at=recorded.checked_at,
                    )
                )
                history.append(response)
                created += 1
        session.commit()
        return created
