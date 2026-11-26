import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import inspect

from app.db.engine import make_engine
from app.db.migrate import upgrade_to_head

BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_upgrade_head_on_empty_sqlite(tmp_path):
    url = f"sqlite:///{tmp_path / 'nested' / 'db.sqlite'}"

    upgrade_to_head(url)

    engine = make_engine(url)
    assert "alembic_version" in inspect(engine).get_table_names()
    engine.dispose()


def test_cli_takes_database_url_from_settings(tmp_path):
    db_path = tmp_path / "cli.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path}"}

    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert db_path.is_file()


def test_sqlite_foreign_keys_enabled(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'fk.db'}")
    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
    engine.dispose()


def test_drafts_have_check_id_foreign_key(tmp_path):
    url = f"sqlite:///{tmp_path / 'draft.db'}"
    upgrade_to_head(url)

    engine = make_engine(url)
    columns = {c["name"] for c in inspect(engine).get_columns("drafts")}
    foreign_keys = inspect(engine).get_foreign_keys("drafts")
    engine.dispose()
    assert "check_id" in columns
    assert any(fk["referred_table"] == "checks" for fk in foreign_keys)
