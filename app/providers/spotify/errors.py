import httpx
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse


class SpotifyError(Exception):
    """Base class for Spotify provider errors."""


class SpotifyNotAuthorizedError(SpotifyError):
    """No usable refresh token: the one-time login has not been done or was revoked."""


class SpotifyAPIError(SpotifyError):
    def __init__(self, status_code: int, message: str, reason: str | None = None) -> None:
        super().__init__(f"Spotify API error {status_code}: {message}")
        self.status_code = status_code
        self.message = message
        self.reason = reason

    @classmethod
    def from_response(cls, response: httpx.Response) -> SpotifyAPIError:
        message = response.text[:200] or response.reason_phrase
        reason = None
        try:
            body = response.json()
        except ValueError:
            body = None
        if isinstance(body, dict):
            error = body.get("error")
            if isinstance(error, dict):
                message = error.get("message") or message
                reason = error.get("reason")
            elif isinstance(error, str):
                message = body.get("error_description") or error
        return cls(response.status_code, message, reason)


class DeviceNotFoundError(SpotifyError):
    def __init__(self, device: str, available: list[str], waited_seconds: float) -> None:
        super().__init__(f"Spotify device {device!r} not found")
        self.device = device
        self.available = available
        self.waited_seconds = waited_seconds


class DeviceRestrictedError(SpotifyError):
    def __init__(self, device: str) -> None:
        super().__init__(f"Spotify device {device!r} does not accept Web API commands")
        self.device = device


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(DeviceNotFoundError)
    async def _device_not_found(_: Request, exc: DeviceNotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={
                "detail": (
                    f"Device {exc.device!r} did not appear in Spotify Connect within "
                    f"{exc.waited_seconds:.0f}s. Is the Spotify app open on it?"
                ),
                "available_devices": exc.available,
            },
        )

    @app.exception_handler(DeviceRestrictedError)
    async def _device_restricted(_: Request, exc: DeviceRestrictedError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": str(exc)})

    @app.exception_handler(SpotifyNotAuthorizedError)
    async def _not_authorized(_: Request, exc: SpotifyNotAuthorizedError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content={"detail": str(exc)}
        )

    @app.exception_handler(SpotifyAPIError)
    async def _api_error(_: Request, exc: SpotifyAPIError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={
                "detail": exc.message,
                "spotify_status": exc.status_code,
                "spotify_reason": exc.reason,
            },
        )
