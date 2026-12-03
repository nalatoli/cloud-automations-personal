import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable

from app.providers.spotify.client import SpotifyClient
from app.providers.spotify.errors import (
    DeviceNotFoundError,
    DeviceRestrictedError,
    SpotifyAPIError,
)
from app.providers.spotify.schemas import (
    Device,
    PlaybackState,
    PlayRequest,
    PlayResponse,
    TransferRequest,
    TransferResponse,
)
from app.providers.spotify.uris import SpotifyURI, parse_spotify_uri

log = logging.getLogger(__name__)

type Op = tuple[str, Callable[[], Awaitable[None]]]


def _matches(device: Device, wanted: str) -> bool:
    wanted = wanted.strip()
    return device.id == wanted or device.name.strip().casefold() == wanted.casefold()


class SpotifyService:
    """Playback orchestration: find the device, move playback there, start the music."""

    def __init__(self, client: SpotifyClient, *, wait_seconds: float, poll_interval: float) -> None:
        self._client = client
        self._wait_seconds = wait_seconds
        self._poll_interval = poll_interval

    async def list_devices(self) -> list[Device]:
        return await self._client.get_devices()

    async def get_playback(self) -> PlaybackState | None:
        return await self._client.get_playback()

    async def wait_for_device(self, name: str, max_wait: float | None) -> tuple[Device, str, float]:
        """Poll Spotify Connect until the device shows up (its app may still be starting).

        Returns the device, its (non-null) ID and how many seconds it took to appear.
        """
        max_wait = self._wait_seconds if max_wait is None else max_wait
        start = time.monotonic()
        while True:
            devices = await self._client.get_devices()
            elapsed = time.monotonic() - start
            device = next((d for d in devices if d.id and _matches(d, name)), None)
            if device and device.id:
                if device.is_restricted:
                    raise DeviceRestrictedError(device.name)
                return device, device.id, round(elapsed, 2)
            if elapsed >= max_wait:
                raise DeviceNotFoundError(name, [d.name for d in devices], max_wait)
            await asyncio.sleep(min(self._poll_interval, max_wait - elapsed))

    async def play(self, req: PlayRequest) -> PlayResponse:
        target = parse_spotify_uri(req.uri)
        device, device_id, waited = await self.wait_for_device(req.device, req.wait_seconds)
        warnings: list[str] = []

        # Make the device active first so shuffle/volume apply to the new session.
        if not device.is_active:
            try:
                await self._client.transfer_playback(device_id, play=False)
            except SpotifyAPIError as exc:
                log.info("Transfer before play failed (%s); playing directly", exc.message)

        shuffle_op: Op | None = None
        ops: list[Op] = []
        if req.shuffle is not None:
            shuffle = req.shuffle
            shuffle_op = (
                f"set shuffle {'on' if shuffle else 'off'}",
                lambda: self._client.set_shuffle(shuffle, device_id),
            )
            ops.append(shuffle_op)
        if req.volume is not None:
            if device.supports_volume:
                volume = req.volume
                ops.append(
                    (f"set volume to {volume}%", lambda: self._client.set_volume(volume, device_id))
                )
            else:
                warnings.append(f"{device.name} does not support remote volume control")

        # Settings can fail while the device is still becoming active; retry those after play.
        failed = await self._run(ops)

        # Spotify always starts a context at its first track, even with shuffle on, so pick a
        # random starting track ourselves.
        offset = None
        if req.shuffle and target.is_context:
            offset = await self._random_offset(target, warnings)

        if target.is_context:
            await self._client.start_playback(device_id, context_uri=target.uri, offset=offset)
        else:
            await self._client.start_playback(device_id, uris=[target.uri])

        # Some devices reset shuffle when a new context starts, so always re-apply it.
        retry = list(failed)
        if shuffle_op and shuffle_op not in retry:
            retry.append(shuffle_op)
        for label, op in retry:
            try:
                await op()
            except SpotifyAPIError as exc:
                warnings.append(f"Could not {label}: {exc.message}")

        return PlayResponse(device=device, uri=target.uri, waited_seconds=waited, warnings=warnings)

    async def load(self, req: PlayRequest) -> PlayResponse:
        """Like play, but leave it paused at 0:00 so it can be resumed later.

        Spotify has no "set without playing" call, so this starts playback and immediately
        pauses and rewinds it.
        """
        response = await self.play(req)
        device_id = response.device.id
        await self._client.pause(device_id)
        await self._client.seek(0, device_id)
        return response

    async def transfer(self, req: TransferRequest) -> TransferResponse:
        device, device_id, waited = await self.wait_for_device(req.device, req.wait_seconds)
        await self._client.transfer_playback(device_id, play=req.play)
        return TransferResponse(device=device, waited_seconds=waited)

    async def pause(self, device_name: str | None) -> None:
        await self._client.pause(await self._optional_device_id(device_name))

    async def resume(self, device_name: str | None) -> None:
        await self._client.resume(await self._optional_device_id(device_name))

    async def _optional_device_id(self, device_name: str | None) -> str | None:
        """Resolve a device name now (no waiting); None means the currently active device."""
        if not device_name:
            return None
        _, device_id, _ = await self.wait_for_device(device_name, max_wait=0)
        return device_id

    async def _random_offset(self, target: SpotifyURI, warnings: list[str]) -> int | None:
        """A random track position in the playlist/album, or None if it can't be determined."""
        if target.kind not in {"playlist", "album"}:
            return None  # Spotify doesn't accept a starting position for artists/shows
        try:
            total = await self._client.get_track_count(target.kind, target.id)
        except SpotifyAPIError as exc:
            warnings.append(
                f"Could not read the {target.kind}'s length ({exc.message}); "
                "the first track plays first, then shuffle continues"
            )
            return None
        if not total or total < 2:
            return None
        return random.randrange(total)  # noqa: S311 - not security-sensitive

    @staticmethod
    async def _run(ops: list[Op]) -> list[Op]:
        failed: list[Op] = []
        for label, op in ops:
            try:
                await op()
            except SpotifyAPIError as exc:
                log.info("Could not %s yet (%s); will retry after play", label, exc.message)
                failed.append((label, op))
        return failed
