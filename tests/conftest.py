from collections.abc import Iterator
from pathlib import Path

import pytest
import respx
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app
from app.providers.spotify.auth import TOKEN_URL

API_KEY = "test-api-key-0123456789abcdef"


@pytest.fixture
def token_file(tmp_path: Path) -> Path:
    return tmp_path / "spotify_token.json"


@pytest.fixture(autouse=True)
def env(tmp_path: Path, token_file: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.chdir(tmp_path)  # make sure a developer's real .env is never read
    monkeypatch.setenv("API_KEY", API_KEY)
    monkeypatch.setenv("SPOTIFY_CLIENT_ID", "client-id")
    monkeypatch.setenv("SPOTIFY_CLIENT_SECRET", "client-secret")
    monkeypatch.setenv("SPOTIFY_REFRESH_TOKEN", "refresh-1")
    monkeypatch.setenv("SPOTIFY_TOKEN_FILE", str(token_file))
    monkeypatch.setenv("SPOTIFY_DEVICE_WAIT_SECONDS", "0.3")
    monkeypatch.setenv("SPOTIFY_DEVICE_POLL_INTERVAL", "0.05")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def spotify() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as mock:
        mock.post(TOKEN_URL).respond(
            json={"access_token": "access-1", "expires_in": 3600, "token_type": "Bearer"}
        )
        yield mock


@pytest.fixture
def client(spotify: respx.MockRouter) -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        test_client.headers["X-API-Key"] = API_KEY
        yield test_client
