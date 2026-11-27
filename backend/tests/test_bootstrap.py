from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from app.config.manuals import RagConfig
from app.db.bootstrap import DEFAULT_SUBSCRIBER_ID, prepare_database
from app.db.models import Subscriber


def subscribers(factory) -> list[Subscriber]:
    with factory() as session:
        return list(session.scalars(select(Subscriber)))


def test_prepare_database_migrates_and_creates_subscriber(tmp_path):
    url = f"sqlite:///{tmp_path / 'boot.db'}"

    engine, factory = prepare_database(url, Decimal("1.50"))

    assert "sessions" in inspect(engine).get_table_names()
    [subscriber] = subscribers(factory)
    assert subscriber.id == DEFAULT_SUBSCRIBER_ID
    assert subscriber.limit_usd == Decimal("1.5")
    engine.dispose()


def test_repeated_start_updates_limit_without_duplicates(tmp_path):
    url = f"sqlite:///{tmp_path / 'boot.db'}"
    first_engine, _ = prepare_database(url, Decimal("1.00"))
    first_engine.dispose()

    engine, factory = prepare_database(url, Decimal("2.50"))

    [subscriber] = subscribers(factory)
    assert subscriber.limit_usd == Decimal("2.5")
    engine.dispose()


def test_app_startup_runs_migrations_and_seeds_subscriber():
    from app.main import app, config

    with TestClient(app):
        factory = app.state.session_factory
        [subscriber] = subscribers(factory)

    assert subscriber.id == DEFAULT_SUBSCRIBER_ID
    assert subscriber.limit_usd == config.settings.subscription_limit_usd


def test_app_startup_connects_hybrid_search_with_config_settings():
    from app.main import app, config
    from app.rag.search import HybridManualSearch

    with TestClient(app):
        search = app.state.manual_search

    assert isinstance(search, HybridManualSearch) and search.available
    assert search._settings.k == config.file("rag.yaml", RagConfig).top_k
