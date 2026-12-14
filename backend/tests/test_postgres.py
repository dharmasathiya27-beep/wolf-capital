"""Optional retained V1 migration compatibility, not the V2 runtime database."""

import os
import uuid

import pytest


@pytest.mark.postgres
@pytest.mark.skipif(
    not os.getenv("WOLF_TEST_DATABASE_URL"),
    reason="Set WOLF_TEST_DATABASE_URL and install legacy extras",
)
def test_legacy_migrations_remain_reversible(monkeypatch: pytest.MonkeyPatch) -> None:
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect, text
    from sqlalchemy.engine import make_url

    from backend.app.core.config import get_settings

    schema = "wolf_legacy_" + uuid.uuid4().hex
    admin = create_engine(os.environ["WOLF_TEST_DATABASE_URL"])
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = make_url(os.environ["WOLF_TEST_DATABASE_URL"]).update_query_dict(
        {"options": f"-csearch_path={schema}"}
    )
    scoped = url.render_as_string(hide_password=False)
    monkeypatch.setenv("DATABASE_URL", scoped)
    get_settings.cache_clear()
    engine = create_engine(scoped)
    try:
        command.upgrade(Config("alembic.ini"), "head")
        assert "assets" in inspect(engine).get_table_names()
        command.downgrade(Config("alembic.ini"), "base")
        assert inspect(engine).get_table_names() == ["alembic_version"]
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()
        get_settings.cache_clear()
