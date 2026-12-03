import json
from pathlib import Path

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from app.providers.spotify.auth import TOKEN_URL

PLAYLIST_ID = "37i9dQZF1DXcBWIGoYBM5M"
PLAYLIST = f"spotify:playlist:{PLAYLIST_ID}"
ALBUM_ID = "4aawyAB9vmqN3uQ7FjRGTy"
TRACK = "spotify:track:4uLU6hMCjMI75M1A2tKUQC"

TV = {
    "id": "tv-id",
    "name": "LG C5",
    "type": "TV",
    "is_active": False,
    "is_restricted": False,
    "volume_percent": 30,
    "supports_volume": True,
}
PHONE = {**TV, "id": "phone-id", "name": "iPhone", "type": "Smartphone", "is_active": True}


def route(mock: respx.MockRouter, method: str, path: str) -> respx.Route:
    return mock.route(method=method, host="api.spotify.com", path=f"/v1{path}")


def devices(*items: dict) -> httpx.Response:
    return httpx.Response(200, json={"devices": list(items)})


def test_health_needs_no_key(client: TestClient) -> None:
    response = client.get("/health", headers={"X-API-Key": ""})
    assert response.status_code == 200


def test_spotify_requires_api_key(client: TestClient) -> None:
    assert client.get("/spotify/devices", headers={"X-API-Key": "wrong"}).status_code == 401
    del client.headers["X-API-Key"]
    assert client.get("/spotify/devices").status_code == 401


def test_list_devices(client: TestClient, spotify: respx.MockRouter) -> None:
    route(spotify, "GET", "/me/player/devices").mock(return_value=devices(TV, PHONE))
    response = client.get("/spotify/devices")
    assert response.status_code == 200
    assert [d["name"] for d in response.json()] == ["LG C5", "iPhone"]


def test_play_playlist_on_inactive_tv(
    client: TestClient, spotify: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.providers.spotify.service.random.randrange", lambda n: 7)
    route(spotify, "GET", "/me/player/devices").mock(return_value=devices(PHONE, TV))
    route(spotify, "GET", f"/playlists/{PLAYLIST_ID}").respond(json={"tracks": {"total": 50}})
    transfer = route(spotify, "PUT", "/me/player").respond(204)
    shuffle = route(spotify, "PUT", "/me/player/shuffle").respond(204)
    volume = route(spotify, "PUT", "/me/player/volume").respond(204)
    play = route(spotify, "PUT", "/me/player/play").respond(204)

    response = client.post(
        "/spotify/play",
        json={"device": "lg c5", "uri": PLAYLIST, "shuffle": True, "volume": 40},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["device"]["id"] == "tv-id"
    assert body["warnings"] == []
    assert json.loads(transfer.calls.last.request.content) == {
        "device_ids": ["tv-id"],
        "play": False,
    }
    assert shuffle.calls.last.request.url.params["state"] == "true"
    assert volume.calls.last.request.url.params["volume_percent"] == "40"
    play_request = play.calls.last.request
    assert play_request.url.params["device_id"] == "tv-id"
    assert json.loads(play_request.content) == {
        "context_uri": PLAYLIST,
        "offset": {"position": 7},
    }
    assert play_request.headers["Authorization"] == "Bearer access-1"
    assert shuffle.call_count == 2  # before play, and re-applied after


def test_play_track_from_link(client: TestClient, spotify: respx.MockRouter) -> None:
    active_tv = {**TV, "is_active": True}
    route(spotify, "GET", "/me/player/devices").mock(return_value=devices(active_tv))
    transfer = route(spotify, "PUT", "/me/player").respond(204)
    play = route(spotify, "PUT", "/me/player/play").respond(204)

    response = client.post(
        "/spotify/play",
        json={
            "device": "LG C5",
            "uri": "https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC?si=x",
        },
    )

    assert response.status_code == 200, response.text
    assert not transfer.called  # already active
    assert json.loads(play.calls.last.request.content) == {"uris": [TRACK]}


def test_play_waits_for_device_to_appear(client: TestClient, spotify: respx.MockRouter) -> None:
    devices_route = route(spotify, "GET", "/me/player/devices")
    devices_route.side_effect = [devices(PHONE), devices(PHONE), devices(PHONE, TV)]
    route(spotify, "PUT", "/me/player").respond(204)
    route(spotify, "PUT", "/me/player/play").respond(204)

    response = client.post("/spotify/play", json={"device": "LG C5", "uri": PLAYLIST})

    assert response.status_code == 200, response.text
    assert devices_route.call_count == 3
    assert response.json()["waited_seconds"] > 0


def test_play_device_never_appears(client: TestClient, spotify: respx.MockRouter) -> None:
    route(spotify, "GET", "/me/player/devices").mock(return_value=devices(PHONE))
    play = route(spotify, "PUT", "/me/player/play").respond(204)

    response = client.post(
        "/spotify/play", json={"device": "LG C5", "uri": PLAYLIST, "wait_seconds": 0.1}
    )

    assert response.status_code == 404
    assert response.json()["available_devices"] == ["iPhone"]
    assert not play.called


def test_play_rejects_bad_uri(client: TestClient) -> None:
    response = client.post("/spotify/play", json={"device": "LG C5", "uri": "not a uri"})
    assert response.status_code == 422


def test_restricted_device(client: TestClient, spotify: respx.MockRouter) -> None:
    route(spotify, "GET", "/me/player/devices").mock(
        return_value=devices({**TV, "is_restricted": True})
    )
    response = client.post("/spotify/play", json={"device": "LG C5", "uri": PLAYLIST})
    assert response.status_code == 409


def test_volume_unsupported_is_a_warning(client: TestClient, spotify: respx.MockRouter) -> None:
    route(spotify, "GET", "/me/player/devices").mock(
        return_value=devices({**TV, "supports_volume": False})
    )
    route(spotify, "PUT", "/me/player").respond(204)
    volume = route(spotify, "PUT", "/me/player/volume").respond(204)
    route(spotify, "PUT", "/me/player/play").respond(204)

    response = client.post("/spotify/play", json={"device": "LG C5", "uri": PLAYLIST, "volume": 50})

    assert response.status_code == 200
    assert not volume.called
    assert "does not support remote volume" in response.json()["warnings"][0]


def test_shuffle_retried_after_play(client: TestClient, spotify: respx.MockRouter) -> None:
    route(spotify, "GET", "/me/player/devices").mock(return_value=devices(TV))
    route(spotify, "GET", f"/playlists/{PLAYLIST_ID}").respond(json={"tracks": {"total": 1}})
    route(spotify, "PUT", "/me/player").respond(204)
    shuffle = route(spotify, "PUT", "/me/player/shuffle")
    shuffle.side_effect = [
        httpx.Response(404, json={"error": {"status": 404, "message": "No active device"}}),
        httpx.Response(204),
    ]
    route(spotify, "PUT", "/me/player/play").respond(204)

    response = client.post(
        "/spotify/play", json={"device": "LG C5", "uri": PLAYLIST, "shuffle": True}
    )

    assert response.status_code == 200
    assert shuffle.call_count == 2
    assert response.json()["warnings"] == []


def test_expired_access_token_is_refreshed(
    client: TestClient, spotify: respx.MockRouter, token_file: Path
) -> None:
    token = spotify.post(TOKEN_URL)
    token.side_effect = [
        httpx.Response(200, json={"access_token": "access-1", "expires_in": 3600}),
        httpx.Response(
            200,
            json={"access_token": "access-2", "expires_in": 3600, "refresh_token": "refresh-2"},
        ),
    ]
    devices_route = route(spotify, "GET", "/me/player/devices")
    devices_route.side_effect = [
        httpx.Response(401, json={"error": {"status": 401, "message": "expired"}}),
        devices(TV),
    ]

    response = client.get("/spotify/devices")

    assert response.status_code == 200
    assert devices_route.calls.last.request.headers["Authorization"] == "Bearer access-2"
    saved = json.loads(token_file.read_text())
    assert saved["refresh_token"] == "refresh-2"  # rotated token persisted


def test_revoked_refresh_token_returns_503(client: TestClient, spotify: respx.MockRouter) -> None:
    spotify.post(TOKEN_URL).respond(
        400, json={"error": "invalid_grant", "error_description": "Refresh token revoked"}
    )
    response = client.get("/spotify/devices")
    assert response.status_code == 503
    assert "spotify_auth" in response.json()["detail"]


def test_spotify_error_maps_to_502(client: TestClient, spotify: respx.MockRouter) -> None:
    route(spotify, "PUT", "/me/player/pause").respond(
        403,
        json={
            "error": {
                "status": 403,
                "message": "Player command failed",
                "reason": "PREMIUM_REQUIRED",
            }
        },
    )
    response = client.post("/spotify/pause")
    assert response.status_code == 502
    assert response.json()["spotify_reason"] == "PREMIUM_REQUIRED"


def test_transfer(client: TestClient, spotify: respx.MockRouter) -> None:
    route(spotify, "GET", "/me/player/devices").mock(return_value=devices(PHONE, TV))
    transfer = route(spotify, "PUT", "/me/player").respond(204)

    response = client.post("/spotify/transfer", json={"device": "LG C5"})

    assert response.status_code == 200
    assert json.loads(transfer.calls.last.request.content) == {
        "device_ids": ["tv-id"],
        "play": True,
    }


def test_playback_nothing_playing(client: TestClient, spotify: respx.MockRouter) -> None:
    route(spotify, "GET", "/me/player").respond(204)
    response = client.get("/spotify/playback")
    assert response.status_code == 200
    assert response.json() is None


def test_load_leaves_track_paused_at_start(client: TestClient, spotify: respx.MockRouter) -> None:
    route(spotify, "GET", "/me/player/devices").mock(return_value=devices(PHONE))
    play = route(spotify, "PUT", "/me/player/play").respond(204)
    pause = route(spotify, "PUT", "/me/player/pause").respond(204)
    seek = route(spotify, "PUT", "/me/player/seek").respond(204)

    response = client.post("/spotify/load", json={"device": "iPhone", "uri": TRACK})

    assert response.status_code == 200, response.text
    assert json.loads(play.calls.last.request.content) == {"uris": [TRACK]}
    assert pause.calls.last.request.url.params["device_id"] == "phone-id"
    seek_params = seek.calls.last.request.url.params
    assert seek_params["position_ms"] == "0"
    assert seek_params["device_id"] == "phone-id"


def test_resume_active_device(client: TestClient, spotify: respx.MockRouter) -> None:
    play = route(spotify, "PUT", "/me/player/play").respond(204)

    response = client.post("/spotify/resume")

    assert response.status_code == 204
    request = play.calls.last.request
    assert "device_id" not in request.url.params
    assert request.content == b""  # no body = resume, not start something new


def test_resume_named_device(client: TestClient, spotify: respx.MockRouter) -> None:
    route(spotify, "GET", "/me/player/devices").mock(return_value=devices(PHONE, TV))
    play = route(spotify, "PUT", "/me/player/play").respond(204)

    response = client.post("/spotify/resume", json={"device": "LG C5"})

    assert response.status_code == 204
    assert play.calls.last.request.url.params["device_id"] == "tv-id"


def test_shuffle_skips_when_length_lookup_fails(
    client: TestClient, spotify: respx.MockRouter
) -> None:
    route(spotify, "GET", "/me/player/devices").mock(
        return_value=devices({**TV, "is_active": True})
    )
    route(spotify, "GET", f"/playlists/{PLAYLIST_ID}").respond(
        403, json={"error": {"status": 403, "message": "Forbidden"}}
    )
    route(spotify, "PUT", "/me/player/shuffle").respond(204)
    play = route(spotify, "PUT", "/me/player/play").respond(204)
    skip = route(spotify, "POST", "/me/player/next").respond(204)

    response = client.post(
        "/spotify/play", json={"device": "LG C5", "uri": PLAYLIST, "shuffle": True}
    )

    assert response.status_code == 200
    assert json.loads(play.calls.last.request.content) == {"context_uri": PLAYLIST}
    assert skip.calls.last.request.url.params["device_id"] == "tv-id"
    assert response.json()["warnings"] == []


def test_shuffle_skips_when_playlist_hides_tracks(
    client: TestClient, spotify: respx.MockRouter
) -> None:
    # Spotify omits the track list for playlists the user doesn't own.
    route(spotify, "GET", "/me/player/devices").mock(
        return_value=devices({**TV, "is_active": True})
    )
    route(spotify, "GET", f"/playlists/{PLAYLIST_ID}").respond(
        json={"id": PLAYLIST_ID, "name": "x"}
    )
    shuffle = route(spotify, "PUT", "/me/player/shuffle").respond(204)
    route(spotify, "PUT", "/me/player/play").respond(204)
    skip = route(spotify, "POST", "/me/player/next").respond(204)

    response = client.post(
        "/spotify/play", json={"device": "LG C5", "uri": PLAYLIST, "shuffle": True}
    )

    assert response.status_code == 200
    assert skip.called
    # set before play, re-applied after, then toggled off/on to reshuffle before the skip
    states = [c.request.url.params["state"] for c in shuffle.calls]
    assert states == ["true", "true", "false", "true"]
    order = [c.request.url.path for c in spotify.calls]
    assert order.index("/v1/me/player/next") == len(order) - 1


def test_shuffle_skip_failure_is_a_warning(client: TestClient, spotify: respx.MockRouter) -> None:
    route(spotify, "GET", "/me/player/devices").mock(
        return_value=devices({**TV, "is_active": True})
    )
    route(spotify, "GET", f"/playlists/{PLAYLIST_ID}").respond(json={})
    route(spotify, "PUT", "/me/player/shuffle").respond(204)
    route(spotify, "PUT", "/me/player/play").respond(204)
    route(spotify, "POST", "/me/player/next").respond(
        403, json={"error": {"status": 403, "message": "Restriction violated"}}
    )

    response = client.post(
        "/spotify/play", json={"device": "LG C5", "uri": PLAYLIST, "shuffle": True}
    )

    assert response.status_code == 200
    assert "Could not skip to a random track" in response.json()["warnings"][0]


def test_load_with_shuffle_skips_then_rewinds(
    client: TestClient, spotify: respx.MockRouter
) -> None:
    route(spotify, "GET", "/me/player/devices").mock(return_value=devices(PHONE))
    route(spotify, "GET", f"/playlists/{PLAYLIST_ID}").respond(json={})
    route(spotify, "PUT", "/me/player/shuffle").respond(204)
    route(spotify, "PUT", "/me/player/play").respond(204)
    skip = route(spotify, "POST", "/me/player/next").respond(204)
    pause = route(spotify, "PUT", "/me/player/pause").respond(204)
    seek = route(spotify, "PUT", "/me/player/seek").respond(204)

    response = client.post(
        "/spotify/load", json={"device": "iPhone", "uri": PLAYLIST, "shuffle": True}
    )

    assert response.status_code == 200
    order = [c.request.url.path for c in spotify.calls]
    assert order.index("/v1/me/player/next") < order.index("/v1/me/player/pause")
    assert order.index("/v1/me/player/pause") < order.index("/v1/me/player/seek")
    assert skip.called and pause.called and seek.called


def test_shuffle_album_uses_random_offset(
    client: TestClient, spotify: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.providers.spotify.service.random.randrange", lambda n: n - 1)
    route(spotify, "GET", "/me/player/devices").mock(
        return_value=devices({**TV, "is_active": True})
    )
    route(spotify, "GET", f"/albums/{ALBUM_ID}").respond(json={"total_tracks": 12})
    route(spotify, "PUT", "/me/player/shuffle").respond(204)
    play = route(spotify, "PUT", "/me/player/play").respond(204)

    response = client.post(
        "/spotify/play",
        json={"device": "LG C5", "uri": f"spotify:album:{ALBUM_ID}", "shuffle": True},
    )

    assert response.status_code == 200
    assert json.loads(play.calls.last.request.content)["offset"] == {"position": 11}


def test_no_offset_without_shuffle(client: TestClient, spotify: respx.MockRouter) -> None:
    route(spotify, "GET", "/me/player/devices").mock(
        return_value=devices({**TV, "is_active": True})
    )
    lookup = route(spotify, "GET", f"/playlists/{PLAYLIST_ID}").respond(
        json={"tracks": {"total": 9}}
    )
    play = route(spotify, "PUT", "/me/player/play").respond(204)

    response = client.post("/spotify/play", json={"device": "LG C5", "uri": PLAYLIST})

    assert response.status_code == 200
    assert not lookup.called
    assert json.loads(play.calls.last.request.content) == {"context_uri": PLAYLIST}
