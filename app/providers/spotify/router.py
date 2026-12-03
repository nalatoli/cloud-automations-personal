from typing import Annotated

from fastapi import APIRouter, Depends, Request, status

from app.core.config import get_settings
from app.core.security import require_api_key
from app.providers.spotify.client import SpotifyClient
from app.providers.spotify.schemas import (
    Device,
    DeviceRequest,
    PlaybackState,
    PlayRequest,
    PlayResponse,
    TransferRequest,
    TransferResponse,
)
from app.providers.spotify.service import SpotifyService

router = APIRouter(prefix="/spotify", tags=["spotify"], dependencies=[Depends(require_api_key)])


def get_service(request: Request) -> SpotifyService:
    settings = get_settings()
    client = SpotifyClient(request.app.state.http, request.app.state.spotify_auth)
    return SpotifyService(
        client,
        wait_seconds=settings.spotify_device_wait_seconds,
        poll_interval=settings.spotify_device_poll_interval,
    )


Service = Annotated[SpotifyService, Depends(get_service)]


@router.get("/devices", summary="List Spotify Connect devices")
async def list_devices(service: Service) -> list[Device]:
    return await service.list_devices()


@router.get("/playback", summary="Current playback state (null if nothing is playing)")
async def get_playback(service: Service) -> PlaybackState | None:
    return await service.get_playback()


@router.post("/play", summary="Play a track/playlist/album/... on a device")
async def play(body: PlayRequest, service: Service) -> PlayResponse:
    return await service.play(body)


@router.post("/load", summary="Load a track/playlist/... on a device, paused at the start")
async def load(body: PlayRequest, service: Service) -> PlayResponse:
    return await service.load(body)


@router.post("/transfer", summary="Move current playback to a device")
async def transfer(body: TransferRequest, service: Service) -> TransferResponse:
    return await service.transfer(body)


@router.post("/pause", status_code=status.HTTP_204_NO_CONTENT, summary="Pause playback")
async def pause(service: Service, body: DeviceRequest | None = None) -> None:
    await service.pause(body.device if body else None)


@router.post("/resume", status_code=status.HTTP_204_NO_CONTENT, summary="Resume playback")
async def resume(service: Service, body: DeviceRequest | None = None) -> None:
    await service.resume(body.device if body else None)
