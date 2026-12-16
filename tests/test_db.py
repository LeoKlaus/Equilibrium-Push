from alembic import command
from sqlalchemy import text

from relay.db import alembic_config, create_db_engine, run_migrations


def test_engine_creates_the_folder_and_sets_pragmas(tmp_path):
    path = tmp_path / "nested" / "relay.db"
    engine = create_db_engine(path)

    with engine.connect() as connection:
        assert connection.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1
    assert path.exists()


def test_migrations_run_on_a_new_database_and_again(tmp_path):
    path = tmp_path / "relay.db"
    run_migrations(path)
    run_migrations(path)


def test_migrations_match_the_models(tmp_path):
    path = tmp_path / "relay.db"
    run_migrations(path)
    command.check(alembic_config(path))
