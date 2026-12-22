import pytest


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch, tmp_path):
    """Tests must not depend on the developer's .env or write into the real data/ folder."""
    try:
        from app.config import settings
    except ImportError:                      # pure-logic tests run without the web dependencies installed
        return
    monkeypatch.setattr(settings, "admin_token", "")
    monkeypatch.setattr(settings, "require_signature", False)
    monkeypatch.setattr(settings, "weather_enabled", True)
    monkeypatch.setattr(settings, "weather_url", "https://api.open-meteo.com/v1/forecast")
    monkeypatch.setattr(settings, "timezone", "Asia/Kolkata")
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{(tmp_path / 'settings_default.db').as_posix()}")


@pytest.fixture()
def factory(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app import models  # noqa: F401
    from app.database.base import Base
    from app.database.session import configure_sqlite
    eng = create_engine(f"sqlite:///{tmp_path / 't.db'}", connect_args={"check_same_thread": False})
    configure_sqlite(eng)
    Base.metadata.create_all(eng)
    yield sessionmaker(bind=eng, expire_on_commit=False)
    eng.dispose()


@pytest.fixture()
def db(factory):
    s = factory()
    yield s
    s.close()


@pytest.fixture()
def client(factory):
    from fastapi.testclient import TestClient
    from app import state
    from app.core.rate_limit import SlidingWindowLimiter
    from app.core.sse import EventHub
    from app.database.session import get_db
    from app.main import app
    from app.simulator.runner import SimRunner

    def override():
        s = factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override
    state.hub = EventHub()
    state.limiter = SlidingWindowLimiter(10_000, 60)
    state.runner = SimRunner(factory, state.hub)
    yield TestClient(app)
    app.dependency_overrides.clear()
