import pytest

import config
from app import create_app


def test_postgres_url_schemes_select_the_psycopg_driver(monkeypatch):
    monkeypatch.setattr(config, "IS_VERCEL", True)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert config._database_uri() == "sqlite:////tmp/agriconnect.db"

    monkeypatch.setenv("DATABASE_URL", "postgres://demo:password@db.example/app")
    assert config._database_uri() == "postgresql+psycopg://demo:password@db.example/app"

    monkeypatch.setenv(
        "DATABASE_URL", "postgresql://demo:password@db.example/app"
    )
    assert config._database_uri() == "postgresql+psycopg://demo:password@db.example/app"


def test_vercel_requires_a_configured_session_secret():
    with pytest.raises(RuntimeError, match="Set SECRET_KEY"):
        create_app({"IS_VERCEL": True, "SECRET_KEY": None})
