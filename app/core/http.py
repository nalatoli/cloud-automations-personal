import httpx
from fastapi import Request

from app.core.config import Settings


def create_http_client(settings: Settings) -> httpx.AsyncClient:
    """One shared client for all outbound provider calls (connection pooling)."""
    return httpx.AsyncClient(
        timeout=settings.http_timeout_seconds,
        headers={"User-Agent": "cloud-automations/0.1"},
    )


def get_http_client(request: Request) -> httpx.AsyncClient:
    return request.app.state.http
