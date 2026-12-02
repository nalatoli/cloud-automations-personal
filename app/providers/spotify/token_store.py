import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class TokenData:
    refresh_token: str
    access_token: str | None = None
    expires_at: float = 0.0  # unix timestamp


class TokenStore:
    """Keeps Spotify OAuth tokens in a JSON file readable only by the service user."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> TokenData | None:
        if not self.path.exists():
            return None
        data = json.loads(self.path.read_text(encoding="utf-8"))
        return TokenData(
            refresh_token=data["refresh_token"],
            access_token=data.get("access_token"),
            expires_at=float(data.get("expires_at", 0.0)),
        )

    def save(self, token: TokenData) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(asdict(token), fh)
        os.replace(tmp, self.path)  # atomic: never leaves a half-written token file
