import asyncio
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select

from app.agent.tools import build_registry
from app.config.errors import ConfigError
from app.config.loader import CONFIG_DIR, load_config
from app.config.ticket_template import TicketTemplate
from app.db.bootstrap import prepare_database
from app.db.models import Draft
from tests.agent_fixtures import TICKET_TEMPLATE, make_context

NAME = "ticket-template.yaml"
VALID = (CONFIG_DIR / NAME).read_text(encoding="utf-8")


@pytest.fixture
def factory(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'tpl.db'}", Decimal("1"))
    yield factory
    engine.dispose()


def load(config_dir: Path):
    return load_config(config_dir=config_dir, schemas={NAME: TicketTemplate}, _env_file=None)


def errors_of(config_dir: Path) -> list[str]:
    with pytest.raises(ConfigError) as error:
        load(config_dir)
    return error.value.lines


def draft_schema(template: TicketTemplate, factory) -> dict:
    context = make_context(factory)
    registry = build_registry(type(context)(**{**context.__dict__, "ticket_template": template}))
    schemas = {s["function"]["name"]: s["function"] for s in registry.schemas()}
    return schemas["prepare_ticket_draft"]


def execute(registry, args: dict):
    return asyncio.run(registry.execute("prepare_ticket_draft", args))


def test_repository_template_is_registered_and_valid():
    config = load_config(config_dir=CONFIG_DIR, _env_file=None)

    template = config.file(NAME, TicketTemplate)
    assert template.fields == [
        "vehicle",
        "conclusion",
        "urgency",
        "operations",
        "spare_parts",
        "references",
    ]
    assert template.conclusion.max_length == 300
    assert (template.operations.min_items, template.operations.max_items) == (1, 10)
    assert template.operations.max_length == 150


def test_broken_template_reports_file_and_field(tmp_path):
    (tmp_path / NAME).write_text(
        VALID.replace("max_length: 300", "max_length: 0"), encoding="utf-8"
    )

    (line,) = errors_of(tmp_path)
    assert line.startswith("config/ticket-template.yaml: conclusion.max_length — ")


def test_missing_template_file_stops_startup(tmp_path):
    assert errors_of(tmp_path) == ["config/ticket-template.yaml — файл не найден"]


def test_fields_must_list_every_template_field(tmp_path):
    (tmp_path / NAME).write_text(VALID.replace("spare_parts, ", ""), encoding="utf-8")

    (line,) = errors_of(tmp_path)
    assert line.startswith("config/ticket-template.yaml: fields — ")


def test_schema_enforces_template_lengths(factory):
    registry = build_registry(make_context(factory))
    base = {"conclusion": "Жёсткая работа", "operations": ["Проверить форсунки"]}

    def run(**changes):
        return execute(registry, {**base, **changes})

    assert run(conclusion="я" * 301).is_error
    assert run(operations=[]).is_error
    assert run(operations=["Проверить"] * 11).is_error
    assert run(operations=["я" * 151]).is_error
    assert "Исправить аргументы" in run(conclusion="я" * 301).text


def test_schema_exposes_limits_from_template(factory):
    template = TICKET_TEMPLATE.model_copy(
        update={
            "conclusion": TICKET_TEMPLATE.conclusion.model_copy(update={"max_length": 42}),
            "operations": TICKET_TEMPLATE.operations.model_copy(
                update={"max_items": 3, "max_length": 20}
            ),
        }
    )

    properties = draft_schema(template, factory)["parameters"]["properties"]

    assert properties["conclusion"]["maxLength"] == 42
    assert properties["operations"]["maxItems"] == 3
    assert properties["operations"]["items"]["maxLength"] == 20


def test_description_contains_wording_rules(factory):
    description = draft_schema(TICKET_TEMPLATE, factory)["description"]

    for rule in (*TICKET_TEMPLATE.conclusion.rules, *TICKET_TEMPLATE.operations.rules):
        assert rule in description
    assert "до 300 символов" in description


def test_draft_fields_follow_template_order(factory):
    context = make_context(factory)
    registry = build_registry(context)
    asyncio.run(registry.execute("run_diagnostics", {}))

    observation = execute(
        registry,
        {"conclusion": "Жёсткая работа", "operations": ["Проверить форсунки"]},
    )

    assert not observation.is_error
    with factory() as db:
        fields = db.scalar(select(Draft)).fields
    assert list(fields) == [
        "vehicle_id",
        "session_id",
        "anomaly_type",
        "conclusion",
        "urgency",
        "operations",
        "spare_parts",
        "references",
    ]


def test_changing_template_order_changes_draft_order(factory):
    reordered = TICKET_TEMPLATE.model_copy(
        update={
            "fields": [
                "operations",
                "conclusion",
                "vehicle",
                "urgency",
                "references",
                "spare_parts",
            ]
        }
    )
    context = make_context(factory)
    registry = build_registry(type(context)(**{**context.__dict__, "ticket_template": reordered}))
    asyncio.run(registry.execute("run_diagnostics", {}))

    execute(registry, {"conclusion": "Жёсткая работа", "operations": ["Проверить форсунки"]})

    with factory() as db:
        assert list(db.scalar(select(Draft)).fields)[:2] == ["operations", "conclusion"]
