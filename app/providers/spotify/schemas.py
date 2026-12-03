from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.providers.spotify.uris import parse_spotify_uri

DEVICE_DESCRIPTION = "Spotify Connect device name (case-insensitive) or device ID"
WAIT_DESCRIPTION = (
    "Max seconds to wait for the device to appear in Spotify Connect. "
    "Defaults to SPOTIFY_DEVICE_WAIT_SECONDS."
)


class Device(BaseModel):
    id: str | None
    name: str
    type: str
    is_active: bool = False
    is_restricted: bool = False
    volume_percent: int | None = None
    supports_volume: bool = True


class PlaybackState(BaseModel):
    is_playing: bool
    device: Device | None = None
    item_name: str | None = None
    item_uri: str | None = None
    context_uri: str | None = None
    shuffle: bool | None = None
    progress_ms: int | None = None

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> PlaybackState:
        item = data.get("item") or {}
        context = data.get("context") or {}
        return cls(
            is_playing=bool(data.get("is_playing")),
            device=Device.model_validate(data["device"]) if data.get("device") else None,
            item_name=item.get("name"),
            item_uri=item.get("uri"),
            context_uri=context.get("uri"),
            shuffle=data.get("shuffle_state"),
            progress_ms=data.get("progress_ms"),
        )


class PlayRequest(BaseModel):
    device: str = Field(min_length=1, description=DEVICE_DESCRIPTION, examples=["Living Room TV"])
    uri: str = Field(
        description=(
            "Spotify URI or open.spotify.com link of a track, episode, playlist, album, "
            "artist or show"
        ),
        examples=["spotify:playlist:37i9dQZF1DXcBWIGoYBM5M"],
    )
    shuffle: bool | None = Field(
        default=None, description="Set shuffle on/off; omit to leave as is"
    )
    volume: int | None = Field(default=None, ge=0, le=100, description="Volume percent")
    wait_seconds: float | None = Field(default=None, ge=0, le=120, description=WAIT_DESCRIPTION)

    @field_validator("uri")
    @classmethod
    def _normalize_uri(cls, value: str) -> str:
        return parse_spotify_uri(value).uri


class PlayResponse(BaseModel):
    device: Device
    uri: str
    waited_seconds: float
    warnings: list[str] = []


class TransferRequest(BaseModel):
    device: str = Field(min_length=1, description=DEVICE_DESCRIPTION)
    play: bool = Field(default=True, description="Start playing on the new device")
    wait_seconds: float | None = Field(default=None, ge=0, le=120, description=WAIT_DESCRIPTION)


class TransferResponse(BaseModel):
    device: Device
    waited_seconds: float


class DeviceRequest(BaseModel):
    device: str | None = Field(
        default=None, description=f"{DEVICE_DESCRIPTION}. Omit for the active device."
    )
