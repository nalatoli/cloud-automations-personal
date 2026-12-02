from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import health
from app.core.config import get_settings
from app.core.http import create_http_client
from app.core.logging import configure_logging
from app.providers import spotify


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    async with create_http_client(settings) as http:
        app.state.http = http
        spotify.init_state(app, http, settings)
        yield


def create_app() -> FastAPI:
    app = FastAPI(title="Cloud Automations", version="0.1.0", lifespan=lifespan)
    app.include_router(health.router)
    spotify.register(app)
    return app


app = create_app()
