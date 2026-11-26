from alembic import context

from app.db import models  # noqa: F401  (регистрирует таблицы в метаданных)
from app.db.base import Base
from app.db.engine import make_engine

target_metadata = Base.metadata


def _database_url() -> str:
    # Из кода адрес передаётся в конфигурации; из CLI берётся из настроек (.env)
    url = context.config.get_main_option("sqlalchemy.url")
    if url:
        return url
    from app.config.settings import load_settings

    return load_settings().database_url


def run_offline() -> None:
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    engine = make_engine(_database_url())
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_offline()
else:
    run_online()
