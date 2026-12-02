import pytest

from app.providers.spotify.uris import parse_spotify_uri

ID = "37i9dQZF1DXcBWIGoYBM5M"


@pytest.mark.parametrize(
    ("value", "kind"),
    [
        (f"spotify:playlist:{ID}", "playlist"),
        (f"spotify:track:{ID}", "track"),
        (f"https://open.spotify.com/playlist/{ID}", "playlist"),
        (f"https://open.spotify.com/track/{ID}?si=abc123", "track"),
        (f"https://open.spotify.com/intl-de/album/{ID}", "album"),
        (f"  spotify:artist:{ID}  ", "artist"),
    ],
)
def test_parse_valid(value: str, kind: str) -> None:
    parsed = parse_spotify_uri(value)
    assert parsed.kind == kind
    assert parsed.uri == f"spotify:{kind}:{ID}"


@pytest.mark.parametrize(
    "value",
    [
        "",
        "spotify:playlist:short",
        f"spotify:user:{ID}",
        f"https://evil.example.com/track/{ID}",
        "chill vibes",
    ],
)
def test_parse_invalid(value: str) -> None:
    with pytest.raises(ValueError):
        parse_spotify_uri(value)


def test_context_vs_track() -> None:
    assert parse_spotify_uri(f"spotify:playlist:{ID}").is_context
    assert not parse_spotify_uri(f"spotify:track:{ID}").is_context
