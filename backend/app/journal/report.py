from collections.abc import Iterable
from decimal import Decimal

from app.config.limits import LimitsConfig
from app.db.search import parse_session_id
from app.journal.metrics import CostSummary

TOTAL_LABEL = "Все"


def parse_groups(specs: Iterable[str]) -> dict[str, list[int]]:
    """`С1=DS-000001,DS-000004` -> {`С1`: [1, 4]}: прогон демо-сценария и его сессии."""
    groups: dict[str, list[int]] = {}
    for spec in specs:
        label, separator, ids = spec.partition("=")
        if not separator or not label.strip():
            raise ValueError(f"ожидается `сценарий=DS-000001,DS-000002`, получено «{spec}»")
        numbers = []
        for raw in ids.split(","):
            number = parse_session_id(raw)
            if number is None:
                raise ValueError(f"«{raw.strip()}» — не id сессии вида DS-000001")
            numbers.append(number)
        groups[label.strip()] = numbers
    return groups


def _usd(value: Decimal) -> str:
    return f"${value:.4f}"


def format_table(rows: dict[str, CostSummary]) -> str:
    header = ("Сценарий", "Сессий", "Ответов", "Цена сессии", "Цена ответа", "Доля кэша")
    body = [
        (
            label,
            str(summary.sessions),
            str(summary.answers),
            _usd(summary.avg_session_cost),
            _usd(summary.avg_answer_cost),
            f"{summary.cached_share:.0%}",
        )
        for label, summary in rows.items()
    ]
    table = [header, *body]
    widths = [max(len(row[column]) for row in table) for column in range(len(header))]
    lines = [
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True))
        for row in table
    ]
    return "\n".join(line.rstrip() for line in lines)


def hosting_line(limits: LimitsConfig) -> str:
    """Хостинг и эмбеддинги на CPU: месячная цена машины на ожидаемое число диагностик."""
    machine = limits.monthly_machine_usd
    count = limits.expected_diagnostics_per_month
    return (
        f"Хостинг и эмбеддинги на CPU: ${machine:.2f} в месяц на {count} диагностик, "
        f"${machine / count:.4f} на диагностику"
    )


def format_report(rows: dict[str, CostSummary], limits: LimitsConfig) -> str:
    return f"{format_table(rows)}\n\n{hosting_line(limits)}"
