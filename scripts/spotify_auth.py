"""One-time Spotify login that produces the refresh token the API server uses.

Run it from the project root on a machine with a web browser (e.g. your PC):

    python -m scripts.spotify_auth

It needs SPOTIFY_CLIENT_ID / SPOTIFY_CLIENT_SECRET (env or .env) and the redirect URI
(default http://127.0.0.1:8888/callback) registered on your Spotify app. The tokens are
written to SPOTIFY_TOKEN_FILE (default data/spotify_token.json); copy that file to the
server's data/ directory.
"""

import secrets
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import httpx
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.providers.spotify.auth import AUTHORIZE_URL, SCOPES, TOKEN_URL
from app.providers.spotify.token_store import TokenData, TokenStore


class AuthSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    spotify_client_id: str
    spotify_client_secret: SecretStr
    spotify_redirect_uri: str = "http://127.0.0.1:8888/callback"
    spotify_token_file: Path = Path("data/spotify_token.json")


def _wait_for_callback(redirect_uri: str) -> dict[str, str]:
    target = urlparse(redirect_uri)
    if target.scheme != "http" or target.hostname != "127.0.0.1":
        sys.exit("SPOTIFY_REDIRECT_URI must look like http://127.0.0.1:8888/callback")
    result: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - stdlib naming
            url = urlparse(self.path)
            if url.path != target.path:
                self.send_error(404)
                return
            result.update({k: v[0] for k, v in parse_qs(url.query).items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Spotify login received. You can close this tab.")

        def log_message(self, *args: object) -> None:
            pass

    with HTTPServer((target.hostname, target.port or 80), Handler) as server:
        while "code" not in result and "error" not in result:
            server.handle_request()
    return result


def main() -> None:
    settings = AuthSettings()  # type: ignore[call-arg]
    state = secrets.token_urlsafe(16)
    url = f"{AUTHORIZE_URL}?" + urlencode(
        {
            "client_id": settings.spotify_client_id,
            "response_type": "code",
            "redirect_uri": settings.spotify_redirect_uri,
            "scope": " ".join(SCOPES),
            "state": state,
            "show_dialog": "true",
        }
    )
    print("Opening the Spotify login page. If no browser opens, visit:\n")
    print(f"  {url}\n")
    webbrowser.open(url)

    params = _wait_for_callback(settings.spotify_redirect_uri)
    if "error" in params:
        sys.exit(f"Spotify login failed: {params['error']}")
    if not secrets.compare_digest(params.get("state", ""), state):
        sys.exit("State mismatch in Spotify callback; aborting.")

    response = httpx.post(
        TOKEN_URL,
        data={
            "grant_type": "authorization_code",
            "code": params["code"],
            "redirect_uri": settings.spotify_redirect_uri,
        },
        auth=(settings.spotify_client_id, settings.spotify_client_secret.get_secret_value()),
        timeout=15,
    )
    if response.is_error:
        sys.exit(f"Token exchange failed ({response.status_code}): {response.text[:300]}")
    payload = response.json()

    TokenStore(settings.spotify_token_file).save(
        TokenData(
            refresh_token=payload["refresh_token"],
            access_token=payload["access_token"],
            expires_at=time.time() + float(payload.get("expires_in", 3600)),
        )
    )
    print(f"Saved Spotify tokens to {settings.spotify_token_file.resolve()}")
    print("Copy that file to the server's data/ directory (it contains a secret).")


if __name__ == "__main__":
    main()
