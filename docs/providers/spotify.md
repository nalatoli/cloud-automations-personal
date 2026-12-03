# Spotify

Controls playback on Spotify Connect devices through the
[Spotify Web API](https://developer.spotify.com/documentation/web-api). Requires a
**Spotify Premium** account.

## How `/spotify/play` works

1. Refresh the access token if it has expired.
2. Poll the Spotify Connect device list until the requested device appears, for up to
   `wait_seconds`.
3. Transfer playback to the device, then apply shuffle/volume if requested.
4. Start the requested URI.

A device only appears in Spotify Connect while a Spotify app is running on it and signed
in to the same account. The Web API can't power on a device or launch the app, so the
caller has to do that first. Step 2 covers the time the app needs to register.

## Endpoints

All need the `X-API-Key` header.

| Method | Path                | Body                                                        |
|--------|---------------------|-------------------------------------------------------------|
| GET    | `/spotify/devices`  |                                                             |
| GET    | `/spotify/playback` |                                                             |
| POST   | `/spotify/play`     | `{"device", "uri", "shuffle"?, "volume"?, "wait_seconds"?}` |
| POST   | `/spotify/load`     | same as `/spotify/play`                                     |
| POST   | `/spotify/transfer` | `{"device", "play"?: true, "wait_seconds"?}`                |
| POST   | `/spotify/pause`    | `{"device"?}`                                               |
| POST   | `/spotify/resume`   | `{"device"?}`                                               |

- `device` is the Connect device name, matched without regard to case, or a device ID.
  List the names with `GET /spotify/devices`.
- `uri` takes `spotify:<track|episode|playlist|album|artist|show>:<id>` or an
  `https://open.spotify.com/...` link (`?si=` and `intl-xx/` are fine).
- `wait_seconds` defaults to `SPOTIFY_DEVICE_WAIT_SECONDS` (max 120).
- If shuffle or volume can't be applied, `/spotify/play` still plays and lists the
  problem in `warnings`.
- `shuffle: true` turns shuffle on, starts at a random track, and turns shuffle on again
  once playback has started. Without this, Spotify always plays the first track first.
  For albums and playlists you own, a random starting track is chosen directly. Spotify
  hides the tracks of other people's playlists from apps in Development mode, and artists
  and shows can't start at a chosen track. For those, playback starts, shuffle is switched off and on
  (so Spotify reshuffles), and it skips once to the next, now random, track. The first track may be heard briefly.
- `/spotify/load` does the same as `/spotify/play`, then pauses at 0:00. Spotify has no
  way to set a track without playing it, so a fraction of a second may be audible. Use it
  when something else will change where the audio goes (such as switching the output to
  an AirPlay speaker) before the music should start. Then call `/spotify/resume`.
- `/spotify/pause` and `/spotify/resume` act on the active device when `device` is omitted.
- `GET /spotify/playback` returns `null` when nothing is playing.

| Status | Meaning                                                                      |
|--------|------------------------------------------------------------------------------|
| 404    | The device didn't appear in time; the response lists `available_devices`     |
| 409    | The device is restricted and doesn't accept Web API commands                 |
| 503    | Spotify isn't authorized (no refresh token, or it was revoked)               |
| 502    | Spotify returned an error (`spotify_status`, `spotify_reason` in the body)   |

```bash
curl -X POST https://automations.example.com/spotify/play \
  -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
  -d '{"device": "Living Room TV", "uri": "spotify:playlist:37i9dQZF1DXcBWIGoYBM5M", "shuffle": true}'
```

## Setup

### 1. Create a Spotify app

In the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard), create an
app and open its **Settings**:

- Add the Redirect URI `http://127.0.0.1:8888/callback`. Spotify accepts plain `http` only
  for the loopback IP, not for `localhost`.
- Check that **Web API** is selected.
- If the app is in Development mode, add the Spotify account under **User Management**.

Put the client ID and secret into `.env` as `SPOTIFY_CLIENT_ID` and
`SPOTIFY_CLIENT_SECRET`.

### 2. Get a refresh token (once)

Run this from the project root on a machine with a browser:

```bash
uv run python -m scripts.spotify_auth
```

The login asks for permission to control playback and to read your playlists. The
playlist permission is only used to count a playlist's tracks for the random shuffle
start. Tokens created before this permission was added still work; private playlists then
use the skip fallback described under Endpoints.

Log in and approve in the browser. This writes `SPOTIFY_TOKEN_FILE` (default
`data/spotify_token.json`). If you ran it somewhere other than the server, copy that file
to the server's `data/` directory. It contains a secret: `chmod 600` it. The service
refreshes the token on its own after that, and saves it again if Spotify rotates it. Run
the script again only if access is revoked (the API then answers `503`).

You can also set `SPOTIFY_REFRESH_TOKEN` in `.env` instead of copying the file. It is
used only when the token file doesn't exist.

## Settings

| Variable                       | Default                           | Purpose                                      |
|--------------------------------|-----------------------------------|----------------------------------------------|
| `SPOTIFY_CLIENT_ID`            | (required)                        | Spotify app client ID                        |
| `SPOTIFY_CLIENT_SECRET`        | (required)                        | Spotify app client secret                    |
| `SPOTIFY_TOKEN_FILE`           | `data/spotify_token.json`         | Where OAuth tokens are stored                |
| `SPOTIFY_REFRESH_TOKEN`        | (unset)                           | Bootstrap refresh token if no token file     |
| `SPOTIFY_REDIRECT_URI`         | `http://127.0.0.1:8888/callback`  | Used only by `scripts/spotify_auth.py`       |
| `SPOTIFY_DEVICE_WAIT_SECONDS`  | `30`                              | Default max wait for a device to appear      |
| `SPOTIFY_DEVICE_POLL_INTERVAL` | `1.5`                             | Seconds between device-list checks           |
