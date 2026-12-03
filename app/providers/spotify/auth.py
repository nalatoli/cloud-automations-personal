import asyncio
import logging
import time

import httpx

from app.providers.spotify.errors import SpotifyAPIError, SpotifyNotAuthorizedError
from app.providers.spotify.token_store import TokenData, TokenStore

log = logging.getLogger(__name__)

AUTHORIZE_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"  # noqa: S105 - a URL, not a secret
SCOPES = (
    "user-read-playback-state",
    "user-modify-playback-state",
    # Only used to read a playlist's length (random start track when shuffling).
    "playlist-read-private",
    "playlist-read-collaborative",
)

# Refresh a little before the token actually expires.
EXPIRY_MARGIN_SECONDS = 60

NOT_AUTHORIZED_HINT = (
    "Spotify is not authorized. Run `python -m scripts.spotify_auth` on a machine with a "
    "browser and copy the token file to the server (see README)."
)


class SpotifyAuth:
    """Hands out a valid access token, refreshing it with the stored refresh token."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        client_id: str,
        client_secret: str,
        store: TokenStore,
        fallback_refresh_token: str | None = None,
    ) -> None:
        self._http = http
        self._client_id = client_id
        self._client_secret = client_secret
        self._store = store
        self._fallback_refresh_token = fallback_refresh_token
        self._token: TokenData | None = None
        self._loaded = False
        self._lock = asyncio.Lock()

    def _load(self) -> None:
        if self._loaded:
            return
        self._token = self._store.load()
        if self._token is None and self._fallback_refresh_token:
            self._token = TokenData(refresh_token=self._fallback_refresh_token)
        self._loaded = True

    async def get_access_token(self) -> str:
        async with self._lock:
            self._load()
            if self._token is None:
                raise SpotifyNotAuthorizedError(NOT_AUTHORIZED_HINT)
            if (
                self._token.access_token
                and self._token.expires_at - EXPIRY_MARGIN_SECONDS > time.time()
            ):
                return self._token.access_token
            return await self._refresh(self._token.refresh_token)

    def invalidate(self, access_token: str) -> None:
        """Force a refresh on next use if Spotify rejected this access token."""
        if self._token and self._token.access_token == access_token:
            self._token.expires_at = 0.0

    async def _refresh(self, refresh_token: str) -> str:
        log.info("Refreshing Spotify access token")
        response = await self._http.post(
            TOKEN_URL,
            data={"grant_type": "refresh_token", "refresh_token": refresh_token},
            auth=(self._client_id, self._client_secret),
        )
        if response.status_code == 400:
            error = SpotifyAPIError.from_response(response)
            raise SpotifyNotAuthorizedError(f"{NOT_AUTHORIZED_HINT} ({error.message})")
        if response.is_error:
            raise SpotifyAPIError.from_response(response)

        payload = response.json()
        self._token = TokenData(
            # Spotify may rotate the refresh token; keep the old one if it doesn't.
            refresh_token=payload.get("refresh_token") or refresh_token,
            access_token=payload["access_token"],
            expires_at=time.time() + float(payload.get("expires_in", 3600)),
        )
        self._store.save(self._token)
        return self._token.access_token
