from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.vehicles import VehicleCard
from app.config.fleet_groups import FleetGroupsConfig
from app.db.checks import stored_result
from app.db.models import Check, DiagnosticSession
from app.rules.engine import LEVELS, PastCheck
from app.rules.result import Urgency


class FleetGroup(StrEnum):
    QUARANTINE = "quarantine"
    ATTENTION = "attention"
    INSUFFICIENT_DATA = "insufficient_data"
    NORMAL = "normal"


# Порядок приоритетного списка
PRIORITY = (
    FleetGroup.QUARANTINE,
    FleetGroup.ATTENTION,
    FleetGroup.INSUFFICIENT_DATA,
    FleetGroup.NORMAL,
)


@dataclass(frozen=True)
class VehicleGroup:
    """Группа ТС и то, по чему ТС сортируется в приоритетном списке."""

    vehicle_id: str
    group: FleetGroup
    urgency: Urgency | None  # последней валидной проверки
    last_checked_at: datetime | None  # последней проверки, включая check_failed
    defects: int  # дефектов в окне
    notify_chief: bool  # с последней проверки


def _group(window: list[PastCheck], defects: int, config: FleetGroupsConfig) -> FleetGroup:
    last = window[0].result if window else None
    critical = last is not None and any(
        scenario in config.critical_scenarios for scenario in last.applied()
    )
    if critical or defects >= config.defect_checks:
        return FleetGroup.QUARANTINE
    if len(window) < config.min_checks:
        return FleetGroup.INSUFFICIENT_DATA
    if defects:
        return FleetGroup.ATTENTION
    return FleetGroup.NORMAL


def vehicle_group(vehicle_id: str, checks: list[Check], config: FleetGroupsConfig) -> VehicleGroup:
    """Группа по проверкам ТС (новые сверху) и сохранённым результатам движка."""
    history = [PastCheck(check.ml_response, stored_result(check)) for check in checks]
    window = [past for past in history if past.is_valid()][: config.window]
    defects = sum(past.is_defect() for past in window)
    last_valid = window[0].result if window else None
    last = history[0].result if history else None
    return VehicleGroup(
        vehicle_id=vehicle_id,
        group=_group(window, defects, config),
        urgency=last_valid.urgency if last_valid else None,
        last_checked_at=checks[0].checked_at if checks else None,
        defects=defects,
        notify_chief=bool(last and last.notify_chief),
    )


def _priority(item: VehicleGroup) -> tuple:
    urgency = LEVELS.index(item.urgency) if item.urgency else -1
    checked = item.last_checked_at.timestamp() if item.last_checked_at else float("-inf")
    return (PRIORITY.index(item.group), -urgency, -checked)


def fleet_groups(
    db: Session, cards: list[VehicleCard], config: FleetGroupsConfig
) -> list[VehicleGroup]:
    """Группы всех ТС реестра в порядке приоритетного списка.

    Не хранятся: считаются при чтении, поэтому меняются после новой проверки и смены M, N.
    """
    rows = db.execute(
        select(Check, DiagnosticSession.vehicle_id)
        .join(DiagnosticSession, Check.session_id == DiagnosticSession.id)
        .order_by(Check.checked_at.desc(), Check.id.desc())
    )
    checks: dict[str, list[Check]] = defaultdict(list)
    for check, vehicle_id in rows:
        checks[vehicle_id].append(check)
    groups = [vehicle_group(card.vehicle_id, checks[card.vehicle_id], config) for card in cards]
    return sorted(groups, key=_priority)
