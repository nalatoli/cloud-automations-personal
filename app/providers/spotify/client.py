import asyncio
import logging
from typing import Any

import httpx

from app.providers.spotify.auth import SpotifyAuth
from app.providers.spotify.errors import SpotifyAPIError
from app.providers.spotify.schemas import Device, PlaybackState

log = logging.getLogger(__name__)

API_BASE = "https://api.spotify.com/v1"
MAX_RETRY_AFTER_SECONDS = 5.0


class SpotifyClient:
    """Thin async wrapper over the Spotify Web API player endpoints."""

    def __init__(self, http: httpx.AsyncClient, auth: SpotifyAuth) -> None:
        self._http = http
        self._auth = auth

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> httpx.Response:
        params = {k: v for k, v in (params or {}).items() if v is not None}
        attempts = 3
        for attempt in range(attempts):
            token = await self._auth.get_access_token()
            response = await self._http.request(
                method,
                f"{API_BASE}{path}",
                params=params,
                json=json,
                headers={"Authorization": f"Bearer {token}"},
            )
            last_attempt = attempt == attempts - 1
            if response.status_code == 401 and attempt == 0:
                log.info("Spotify rejected the access token; refreshing and retrying")
                self._auth.invalidate(token)
                continue
            if response.status_code == 429 and not last_attempt:
                retry_after = float(response.headers.get("Retry-After", "1"))
                if retry_after <= MAX_RETRY_AFTER_SECONDS:
                    log.warning("Spotify rate limited; retrying in %.1fs", retry_after)
                    await asyncio.sleep(retry_after)
                    continue
            if response.is_error:
                raise SpotifyAPIError.from_response(response)
            return response
        raise AssertionError("unreachable")  # pragma: no cover

    async def get_devices(self) -> list[Device]:
        response = await self._request("GET", "/me/player/devices")
        return [Device.model_validate(d) for d in response.json().get("devices", [])]

    async def get_playback(self) -> PlaybackState | None:
        response = await self._request("GET", "/me/player")
        if response.status_code == 204 or not response.content:
            return None
        return PlaybackState.from_api(response.json())

    async def transfer_playback(self, device_id: str, *, play: bool) -> None:
        await self._request("PUT", "/me/player", json={"device_ids": [device_id], "play": play})

    async def start_playback(
        self,
        device_id: str,
        *,
        context_uri: str | None = None,
        uris: list[str] | None = None,
        offset: int | None = None,
    ) -> None:
        body: dict[str, Any] = {}
        if context_uri:
            body["context_uri"] = context_uri
        if uris:
            body["uris"] = uris
        if offset is not None:
            body["offset"] = {"position": offset}
        await self._request("PUT", "/me/player/play", params={"device_id": device_id}, json=body)

    async def get_track_count(self, kind: str, item_id: str) -> int | None:
        """Number of tracks in a playlist or album."""
        if kind == "album":
            response = await self._request("GET", f"/albums/{item_id}")
            return response.json().get("total_tracks")
        if kind == "playlist":
            response = await self._request("GET", f"/playlists/{item_id}")
            data = response.json()
            # Spotify has used both "tracks" and "items" for the playlist's item page.
            page = data.get("tracks") or data.get("items") or {}
            return page.get("total") if isinstance(page, dict) else None
        return None

    async def skip_next(self, device_id: str | None = None) -> None:
        await self._request("POST", "/me/player/next", params={"device_id": device_id})

    async def resume(self, device_id: str | None = None) -> None:
        await self._request("PUT", "/me/player/play", params={"device_id": device_id})

    async def seek(self, position_ms: int, device_id: str | None = None) -> None:
        await self._request(
            "PUT",
            "/me/player/seek",
            params={"position_ms": position_ms, "device_id": device_id},
        )

    async def pause(self, device_id: str | None = None) -> None:
        await self._request("PUT", "/me/player/pause", params={"device_id": device_id})

    async def set_shuffle(self, state: bool, device_id: str) -> None:
        await self._request(
            "PUT",
            "/me/player/shuffle",
            params={"state": "true" if state else "false", "device_id": device_id},
        )

    async def set_volume(self, percent: int, device_id: str) -> None:
        await self._request(
            "PUT",
            "/me/player/volume",
            params={"volume_percent": percent, "device_id": device_id},
        )
