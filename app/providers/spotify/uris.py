import re
from dataclasses import dataclass

TRACK_KINDS = frozenset({"track", "episode"})
CONTEXT_KINDS = frozenset({"playlist", "album", "artist", "show"})
_KINDS = "|".join(sorted(TRACK_KINDS | CONTEXT_KINDS))

_URI_RE = re.compile(rf"^spotify:(?P<kind>{_KINDS}):(?P<id>[A-Za-z0-9]{{22}})$")
_URL_RE = re.compile(
    rf"^https?://open\.spotify\.com/(?:intl-[A-Za-z-]+/)?(?P<kind>{_KINDS})/"
    r"(?P<id>[A-Za-z0-9]{22})(?:[/?#].*)?$"
)


@dataclass(frozen=True)
class SpotifyURI:
    kind: str
    id: str

    @property
    def uri(self) -> str:
        return f"spotify:{self.kind}:{self.id}"

    @property
    def is_context(self) -> bool:
        """Playlists/albums/artists/shows play as a context; tracks/episodes as a list."""
        return self.kind in CONTEXT_KINDS


def parse_spotify_uri(value: str) -> SpotifyURI:
    """Accept `spotify:<kind>:<id>` or an `https://open.spotify.com/<kind>/<id>` link."""
    value = value.strip()
    match = _URI_RE.match(value) or _URL_RE.match(value)
    if not match:
        raise ValueError(
            "Expected a Spotify URI like spotify:playlist:<id> or an open.spotify.com link "
            f"to a {', '.join(sorted(TRACK_KINDS | CONTEXT_KINDS))}"
        )
    return SpotifyURI(kind=match["kind"], id=match["id"])
