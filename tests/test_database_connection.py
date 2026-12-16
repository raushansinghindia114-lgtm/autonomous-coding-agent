
from src.database.connection import (
    build_database_url,
    create_database_engine
)


def configure_env(monkeypatch):

    monkeypatch.setenv("POSTGRES_USER", "test_user")
    monkeypatch.setenv("POSTGRES_PASSWORD", "example@password")
    monkeypatch.setenv("POSTGRES_DB", "test_db")
    monkeypatch.setenv("POSTGRES_HOST", "127.0.0.1")
    monkeypatch.setenv("POSTGRES_PORT", "5433")


def test_database_url(monkeypatch):

    configure_env(monkeypatch)

    url = build_database_url()

    assert url.drivername == "postgresql+psycopg"
    assert url.username == "test_user"
    assert url.database == "test_db"
    assert url.port == 5433


def test_special_character_password(monkeypatch):

    configure_env(monkeypatch)

    url = build_database_url()

    assert url.password == "example@password"


def test_create_engine(monkeypatch):

    configure_env(monkeypatch)

    engine = create_database_engine()

    try:

        assert engine.pool.size() == 5

    finally:

        engine.dispose()
