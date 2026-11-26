from decimal import Decimal

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.engine import make_engine, make_session_factory
from app.db.migrate import upgrade_to_head
from app.db.models import Subscriber

# На хакатоне один подписчик; id фиксирован, лимит берётся из SUBSCRIPTION_LIMIT_USD
DEFAULT_SUBSCRIBER_ID = "default"


def ensure_subscriber(session: Session, limit_usd: Decimal) -> Subscriber:
    """Создаёт подписчика по умолчанию; у существующего обновляет лимит."""
    subscriber = session.get(Subscriber, DEFAULT_SUBSCRIBER_ID)
    if subscriber is None:
        subscriber = Subscriber(id=DEFAULT_SUBSCRIBER_ID, limit_usd=limit_usd)
        session.add(subscriber)
    else:
        subscriber.limit_usd = limit_usd
    session.commit()
    return subscriber


def prepare_database(
    database_url: str, subscription_limit_usd: Decimal
) -> tuple[Engine, sessionmaker[Session]]:
    """Старт бэкенда: миграции, затем подписчик."""
    upgrade_to_head(database_url)
    engine = make_engine(database_url)
    factory = make_session_factory(engine)
    with factory() as session:
        ensure_subscriber(session, subscription_limit_usd)
    return engine, factory
