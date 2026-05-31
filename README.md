# Teams Presence Poller

A lightweight Python service that polls your Microsoft Teams presence via the
Graph API and exposes it as a JSON HTTP endpoint — consumable by Home
Assistant, dashboards, smart lights, or any HTTP client.

```
Microsoft Graph API  →  teams-presence-poller  →  GET /presence (JSON)
                                                         ↑
                                              Home Assistant REST sensor
```

**Minimum permissions required:** `Presence.Read` (delegated) — no admin
consent needed.  Any Entra ID work or school account works out of the box.

---

## How it works

A background task polls `GET /me/presence` every 30 seconds (configurable)
and caches the result.  A FastAPI HTTP server serves the cached state
instantly.  Authentication uses the OAuth 2.0 Device Code flow: on first run
you visit a URL and enter a short code to sign in; your token is then
persisted locally so subsequent starts require no interaction.

### Why polling instead of Graph webhooks?

Graph change notifications for presence require `Presence.Read.All`
(broader scope), a publicly accessible HTTPS endpoint, mandatory payload
encryption with a TLS certificate, and hourly subscription renewal.  More
importantly, Teams itself updates presence on a poll-based model internally,
so webhook delivery latency is still 1–3 minutes after an actual status
change — the same order as a 30-second poll.  Polling is simpler, needs
fewer permissions, and is equivalently responsive for home automation.

---

## Prerequisites

- Python 3.11+ **or** Docker
- A Microsoft Entra ID work or school account (Microsoft 365)
- A free Azure app registration (one-time, ~5 minutes)

---

## Step 1 — Register an Azure app

1. Sign in to [entra.microsoft.com](https://entra.microsoft.com) (or
   [portal.azure.com](https://portal.azure.com) → Microsoft Entra ID).
2. Go to **App registrations** → **New registration**.
3. Fill in:
   - **Name:** `Teams Presence Poller` (or anything)
   - **Supported account types:** *Accounts in any organizational directory
     (Any Microsoft Entra ID tenant — Multitenant)*
   - **Redirect URI:** leave blank
4. Click **Register**.  Copy the **Application (client) ID** — you'll need
   this as `CLIENT_ID`.
5. Go to **Authentication** → under **Advanced settings** set
   **Allow public client flows** to **Yes** → **Save**.
6. Go to **API permissions** → **Add a permission** → **Microsoft Graph** →
   **Delegated permissions** → search for `Presence.Read` → **Add
   permissions**.

   > You do **not** need to click "Grant admin consent".  Users consent
   > for themselves during the sign-in flow.

---

## Step 2 — Configure

Copy `.env.example` to `.env` and set your client ID:

```bash
cp .env.example .env
```

```dotenv
CLIENT_ID=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
```

All other settings are optional (see `.env.example` for descriptions).

---

## Step 3 — Run

### Option A: Python (native)

```bash
pip install .
teams-presence
```

### Option B: Docker Compose

```bash
docker compose up
```

> **First run only:** the service will print a device code prompt like:
>
> ```
> To sign in, use a web browser to open https://microsoft.com/devicelogin
> and enter the code XXXXX-XXXXX to authenticate.
> ```
>
> Visit that URL, enter the code, and sign in with your M365 account.
> The token is saved to a persistent cache; subsequent starts are silent.

---

## Endpoints

| Endpoint | Description |
|---|---|
| `GET /presence` | Current Teams presence as JSON |
| `GET /health` | Service health, auth status, last poll time |

### Example `/presence` response

```json
{
  "availability": "Busy",
  "activity": "InAMeeting",
  "out_of_office": null,
  "last_updated": "2025-05-31T10:30:00+00:00"
}
```

### Presence values

**`availability`:** `Available`, `AvailableIdle`, `Away`, `BeRightBack`,
`Busy`, `BusyIdle`, `DoNotDisturb`, `Offline`, `PresenceUnknown`

**`activity`:** `Available`, `Away`, `BeRightBack`, `Busy`, `DoNotDisturb`,
`InACall`, `InAConferenceCall`, `Inactive`, `InAMeeting`, `Offline`,
`OffWork`, `OutOfOffice`, `Presenting`, `UrgentInterruptionsOnly`, `Unknown`

---

## Home Assistant integration

Copy the files from `home_assistant/` and replace `<POLLER_HOST>` with the
LAN IP or hostname of the machine running this service.

### `rest_sensors.yaml`

Add to your `configuration.yaml` (or a
[packages](https://www.home-assistant.io/docs/configuration/packages/)
file):

```yaml
sensor:
  - platform: rest
    resource: http://192.168.1.50:8080/presence
    name: Teams Availability
    unique_id: teams_presence_availability
    value_template: "{{ value_json.availability }}"
    json_attributes:
      - activity
      - out_of_office
      - last_updated
    scan_interval: 30
```

### `template_sensors.yaml`

Adds a unified `sensor.teams_status` entity with icon mapping and a
human-readable `friendly_availability` attribute.

### Icon mapping

| Availability | Icon |
|---|---|
| Available / AvailableIdle | `mdi:check-circle-outline` |
| Busy / BusyIdle | `mdi:minus-circle-outline` |
| DoNotDisturb | `mdi:do-not-disturb` |
| BeRightBack | `mdi:clock-fast` |
| Away | `mdi:clock-outline` |
| Offline | `mdi:circle-off-outline` |

---

## Running as a background service (Linux / Raspberry Pi)

Create `/etc/systemd/system/teams-presence.service`:

```ini
[Unit]
Description=Teams Presence Poller
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=<your-user>
WorkingDirectory=/path/to/teams-presence-poller
EnvironmentFile=/path/to/teams-presence-poller/.env
ExecStart=/path/to/venv/bin/teams-presence
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now teams-presence
```

---

## Configuration reference

| Variable | Default | Description |
|---|---|---|
| `CLIENT_ID` | *(required)* | Azure app registration client ID |
| `TENANT_ID` | `common` | Tenant ID or `common` for any org |
| `POLL_INTERVAL_SECONDS` | `30` | Seconds between Graph API polls |
| `PORT` | `8080` | HTTP server port |
| `TOKEN_CACHE_PATH` | `~/.teams_presence_token_cache` | Token cache file path |

---

## Troubleshooting

**"CLIENT_ID field required" on startup**
Set `CLIENT_ID` in `.env` or as an environment variable.

**"Authentication failed" / device code prompt loops**
Ensure **Allow public client flows** is set to **Yes** in your app
registration's Authentication settings.

**`/presence` returns `"availability": "Unknown"`**
The first poll hasn't completed yet.  Wait up to `POLL_INTERVAL_SECONDS`
seconds, then try again.

**Home Assistant sensor shows "unavailable"**
Check that the poller is reachable from HA (`curl http://<host>:8080/health`).
Ensure no firewall is blocking port 8080 between HA and the poller host.

**Token expired / re-authentication needed after restart**
The token cache persists refresh tokens (valid ~90 days).  If the cache file
is deleted or the machine is offline for >90 days, re-authentication is
required.  For Docker, verify the `token-cache` volume is intact.
