# Cloud Automations

A FastAPI service that exposes automations against cloud provider APIs as simple,
authenticated HTTP endpoints. It is meant to be self-hosted (for example in a Proxmox LXC)
behind a TLS reverse proxy, and called by any HTTP client: scripts, home automation,
scheduled jobs, other services.

Each cloud provider lives in its own package and is mounted under its own path prefix.

## Providers

| Provider | Prefix      | Docs                                                   |
|----------|-------------|--------------------------------------------------------|
| Spotify  | `/spotify`  | [docs/providers/spotify.md](docs/providers/spotify.md) |

## Layout

```
app/
  main.py                  app factory + lifespan (shared httpx client, provider state)
  core/                    settings, API-key auth, HTTP client, logging
  api/health.py            GET /health (no auth)
  providers/<name>/        one package per provider (see "Adding a provider")
scripts/                   one-off helper scripts (e.g. provider OAuth logins)
deploy/                    systemd unit + nginx example
docs/providers/            per-provider setup and endpoint docs
tests/                     pytest; provider APIs are mocked with respx
data/                      runtime state such as OAuth tokens (gitignored)
```

## API basics

- Every provider endpoint requires the `X-API-Key` header, matching `API_KEY` in `.env`.
- `GET /health` needs no key and returns `{"status": "ok"}`.
- Interactive docs are at `/docs`. Click **Authorize** to enter the key.
- When a provider's API returns an error, the response is `502` and includes the
  provider's status and message.

## Setup

### 1. Configure

```bash
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(32))"   # use as API_KEY
```

Fill in `API_KEY` and the variables for each provider you use. Some providers need a
one-time step first (such as an OAuth login); see the provider's doc.

### 2. Install

The commands below run as `root`, which is the default login in a new LXC. On a host
where you use a normal account, prefix them with `sudo`.

[uv](https://docs.astral.sh/uv/) is recommended. It installs into the project's `.venv`
from `pyproject.toml` and `uv.lock`.

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
useradd --system --home /opt/cloud-automations --shell /usr/sbin/nologin cloudauto
# copy the project to /opt/cloud-automations, then:
cd /opt/cloud-automations
uv sync --no-dev --python-preference only-system   # or: .venv/bin/pip install .
chmod 600 .env
chown -R cloudauto:cloudauto /opt/cloud-automations
```

`--python-preference only-system` makes the `.venv` use the system Python 3.14. Without
it, uv may download its own Python into `/root/.local/share/uv`, which the `cloudauto`
service user can't read.

### 3. Run with systemd

Edit `deploy/cloud-automations.service` (paths, `NGINX_IP`), then:

```bash
cp deploy/cloud-automations.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now cloud-automations
journalctl -u cloud-automations -f
```

The app listens on port 8000. Firewall it so that only the reverse proxy can reach it. If
the service fails with status `226/NAMESPACE` inside an LXC, enable nesting on the
container or comment out the hardening lines in the unit.

### 4. Reverse proxy (nginx)

Use `deploy/nginx.conf.example`. It sets up TLS, a basic rate limit, and a generous
`proxy_read_timeout`, because some endpoints wait on the provider (up to 120s).

## Adding a provider

1. Create `app/providers/<name>/` with:
   - `router.py`: an `APIRouter(prefix="/<name>", dependencies=[Depends(require_api_key)])`
   - `schemas.py`: request/response models
   - `client.py`: a thin async wrapper over the provider's API, using the shared
     `app.state.http` client
   - `service.py`: the orchestration logic the endpoints call
   - `errors.py`: provider exceptions plus a `register_exception_handlers(app)`
   - `auth.py` / `token_store.py`, only if the provider needs credentials beyond static keys
   - `__init__.py`: `register(app)` (router + exception handlers) and, if needed,
     `init_state(app, http, settings)` for long-lived objects
2. Add its settings to `app/core/config.py`, prefixed with the provider name
   (`<NAME>_...`), and document them in `.env.example`.
3. Wire it up in `app/main.py`: call `<name>.register(app)` in `create_app()` and
   `<name>.init_state(...)` in `lifespan()`.
4. Add tests under `tests/<name>/`, mocking the provider with respx.
5. Add `docs/providers/<name>.md` and a row to the Providers table above.

## Development

```bash
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run uvicorn app.main:app --reload
```
