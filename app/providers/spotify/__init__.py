"""Spotify Web API provider: Spotify Connect playback control."""

import httpx
from fastapi import FastAPI

from app.core.config import Settings
from app.providers.spotify.auth import SpotifyAuth
from app.providers.spotify.errors import register_exception_handlers
from app.providers.spotify.router import router
from app.providers.spotify.token_store import TokenStore


def register(app: FastAPI) -> None:
    app.include_router(router)
    register_exception_handlers(app)


def init_state(app: FastAPI, http: httpx.AsyncClient, settings: Settings) -> None:
    fallback = settings.spotify_refresh_token
    app.state.spotify_auth = SpotifyAuth(
        http,
        client_id=settings.spotify_client_id,
        client_secret=settings.spotify_client_secret.get_secret_value(),
        store=TokenStore(settings.spotify_token_file),
        fallback_refresh_token=fallback.get_secret_value() if fallback else None,
    )
