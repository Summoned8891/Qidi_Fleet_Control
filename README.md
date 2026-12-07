# QIDI Fleet Control

A lightweight, self-hosted **Klipper / Moonraker fleet dashboard** built for **QIDI Q2** (and other Klipper/Moonraker 3D printers), with native support for **QIDI Box**, **Spoolman**, **go2rtc** camera offloading, **3D Bed Mesh**, **Shake&Tune** auto-detection, **live system & temperature charts**, and **timelapse archiving**.

Configure everything **directly in your browser** (Easy Setup) or configure every file manually for full homelab control (Advanced Setup). Runs via **Docker Compose** (prebuilt multi-arch images on GHCR) or locally on **Windows / macOS / Linux** without Docker.

![QIDI Fleet Control Dashboard](docs/screenshots/dashboard-fleet.png)

---

## Screenshots

| Interactive 3D Bed Mesh & Calibration | Browser-Based Fleet Setup & Settings |
| :---: | :---: |
| ![3D Bed Mesh](docs/screenshots/calibration-bedmesh.png) | ![Fleet Setup & Settings](docs/screenshots/settings-setup.png) |

---

## Table of Contents

- [Important Disclaimers & Safety Warnings](#important-disclaimers--safety-warnings)
- [Transparency: What This App Touches](#transparency-what-this-app-touches)
- [Features](#features)
- [Prerequisites (Before You Start)](#prerequisites-before-you-start)
- [Part 1: Easy Setup (Recommended — Configure in Browser)](#part-1-easy-setup-recommended--configure-in-browser)
  - [Easy Option A: Docker Compose (Server / Pi / NAS / PC)](#easy-option-a-docker-compose-server--pi--nas--pc)
  - [Easy Option B: Localhost on Your PC (No Docker)](#easy-option-b-localhost-on-your-pc-no-docker)
- [Part 2: Advanced / Manual Setup (Full Control)](#part-2-advanced--manual-setup-full-control)
  - [Step 1: Directory Layout](#step-1-directory-layout)
  - [Step 2: Configure `config/printers.json`](#step-2-configure-configprintersjson)
  - [Step 3: Configure `.env`](#step-3-configure-env)
  - [Step 4: Configure `go2rtc` & HTTPS Reverse Proxy (Optional)](#step-4-configure-go2rtc--https-reverse-proxy-optional)
  - [Step 5: Configure Spoolman & `moonraker.conf` (Optional)](#step-5-configure-spoolman--moonrakerconf-optional)
  - [Step 6: Start with Docker (Linux Host Metrics / Build) or Pure Python](#step-6-start-with-docker-linux-host-metrics--build-or-pure-python)
- [Updating & Rollback (Zero Data Loss)](#updating--rollback-zero-data-loss)
- [Optional: Installing Klippain Shake&Tune](#optional-installing-klippain-shaketune)
- [Optional: On-Demand Printer Process Inspection (SSH)](#optional-on-demand-printer-process-inspection-ssh)
- [Troubleshooting & FAQ](#troubleshooting--faq)
- [License](#license)

---

## Important Disclaimers & Safety Warnings

> [!CAUTION]
> **Read carefully before using this software with physical 3D printers:**
>
> 1. **Unofficial Community Project:** QIDI Fleet Control is an independent open-source project and is **not affiliated with, endorsed by, or supported by QIDI Tech, Klipper, Moonraker, Spoolman, or Klippain**.
> 2. **Physical Hardware & Fire Safety:** This panel sends live G-code commands to your printers (homing, axis jogging, bed mesh probing, QIDI Box heater presets, cancelling prints, and Emergency Stop). Always verify the build plate is clear before running motion or calibration routines, and **never leave heating printers unattended** without proper safety precautions.
> 3. **Network Security — DO NOT Expose Directly to the Public Internet:** QIDI Fleet Control and Moonraker have **no built-in login/authentication**. Run this dashboard **only on your trusted local network (LAN)** or access it remotely through a private VPN such as **WireGuard** or **Tailscale**. Do **not** port-forward port `8080`, `7125`, `7912`, or `1984` to the public internet.
> 4. **QIDI Q2 Low-RAM Warning (~487 MB RAM):** QIDI Q2 mainboards have limited RAM. When running **Shake&Tune**, always keep `FREQ_END <= 150 Hz` (enforced by this panel) and avoid running heavy tasks while printing.
> 5. **Back Up Your Printer Configs First:** Before editing `moonraker.conf` or `printer.cfg` (for Spoolman or Shake&Tune), always download a backup copy of your printer's `config/` folder from Fluidd.
> 6. **Timelapse Deletion Flag:** `TIMELAPSE_DELETE_SOURCE` is `false` by default (copy-only). Only enable source deletion after verifying that timelapses are safely archived in your storage directory.
> 7. **Use at Your Own Risk:** Provided "AS IS" under the MIT License without warranty of any kind.

---

## Transparency: What This App Touches

- **Zero telemetry, zero analytics, zero cloud connections.** The frontend loads no external CDNs, scripts, or web fonts.
- **Outbound connections go strictly to the IPs you configure:** your printers' Moonraker API (`:7125`), camera streams, and optionally your Spoolman server (`:7912`).
- **All settings are stored in plain JSON** inside `./config/printers.json` and `./config/settings.json` — inspect or edit them anytime.
- **Built-in CSRF protection:** all `POST` API endpoints require the `X-Fleet-Control: 1` header and same-origin verification so malicious websites in other browser tabs cannot trigger E-Stop or Cancel on your LAN.
- **Localhost mode binds to `127.0.0.1` by default** (no Windows Firewall prompt, accessible only from your own PC unless you explicitly set `BIND_HOST=0.0.0.0`).
- **Docker images are built publicly via GitHub Actions** ([`.github/workflows/docker-publish.yml`](.github/workflows/docker-publish.yml)) and run as a non-root user (`appuser`).

---

## Features

- **In-Browser Fleet Setup, Inline Rename & Backup:** Add/edit printers by IP, test Moonraker connectivity with one click, rename printers inline (`✎`), and export/import your full configuration as JSON — applied live without restarting.
- **Customizable Layout, Languages & Visible Sections:** Switch between **Standard Grid** and **Horizontal Strip** (single-row widescreen) layouts, choose from **18 built-in UI languages** (English, Polish, Kashubian, German, Spanish, French, Italian, Portuguese, Greek, Ukrainian, Swedish, Danish, Norwegian, Hindi, Arabic with RTL, Chinese, Japanese, Korean — easily extensible via `static/i18n/*.json`), pick from 8 themes, and hide/show any dashboard section in Settings.
- **Recent Prints Catalog & Native Reprint:** Browse Moonraker print history with thumbnails, color-coded tags (`PROD`, `TEST`, `CAL`, `WORK`, `FUN`), favorites (`★` pinned to top), search/sorting, and one-click **Reprint** with an automatic **Filament Pre-Flight Check** against QIDI Box slots. *(Tested on QIDI Q2 only — see [`docs/REPRINT_AND_CATALOG.md`](docs/REPRINT_AND_CATALOG.md) for how it works and safety warnings.)*
- **Multi-Printer Fleet Overview:** Monitor 1 to 20+ Klipper/Moonraker printers on a single responsive dashboard with locked card proportions (zero layout shift during 5s refreshes).
- **Quick Per-Printer Camera & Light Toggles:** Dedicated `Cam` and `Light` chips right in each printer's header (plus a global `All Cameras` toggle).
- **QIDI Box Visual Rack & Spoolman Sync (5 Spool Styles):**
  - Displays humidity, box temperature, drying status, and all 4 spool slots.
  - Choose from **5 spool visualization styles** in Settings: *Classic Spool (Ring SVG)*, *AMS Hub (Block & PTFE Diagram)*, *Spool Roll (Side View)*, *Filament Level Bar*, or *Compact Swatch*.
  - Built-in QIDI Box heater presets (`OFF`, `45°C`, `55°C`, `65°C`) and optional click-to-link **Spoolman** spools.
  - Works **with or without Spoolman** — for reliable OrcaSlicer multi-color/slot switching on QIDI Q2, see [`docs/ORCASLICER_QIDI_BOX.md`](docs/ORCASLICER_QIDI_BOX.md) and [`examples/orca_box_sync.cfg`](examples/orca_box_sync.cfg).
- **Light & Fan Controls:** Toggle chamber light (`caselight`) and adjust Part, Aux, and Chamber fans via sliders or quick toggles.
- **Dual Camera Modes:** `direct` (MJPEG straight from printer) or `go2rtc` (WebRTC/MSE offload). Cameras start paused by default to save bandwidth and printer CPU.
- **Calibration & Motion Page (`/printer/{id}`):**
  - Toolhead position, Homing (`G28`, X/Y, Z), Motors Off (`M84`), safe X/Y/Z jogging (`SAVE_GCODE_STATE` / `RESTORE_GCODE_STATE`, blocked while printing or unhomed).
  - **Interactive 3D Bed Mesh Viewer:** Drag-to-rotate 3D surface rendered on Canvas, profile switcher, `BED_MESH_CALIBRATE`, `BED_MESH_CLEAR`, and `SAVE_CONFIG`.
  - **Shake&Tune Auto-Detection:** Automatically detects if Klippain Shake&Tune is installed via Moonraker. If not installed, controls are **gracefully greyed out** with setup guidance.
- **System & Resource Monitoring (Collapsible):** Cross-platform host telemetry (`psutil` / Linux `/proc`) + per-printer Moonraker `/machine/proc_stats` + optional on-demand SSH process inspector.
- **Live 1-Hour Temperature History Charts (Collapsible):** Nozzle, Bed, Chamber, and QIDI Box curves per printer.
- **Automatic Timelapse Archiving (Collapsible, Optional):** Periodically copies `.mp4`/`.mkv`/`.webm` timelapses from each printer to local storage.
- **Connection Speed & Latency Test:** Built-in ping/jitter/download/upload test between your browser and the Fleet Control host.
- **8 Built-In UI Themes:** Midnight Slate, Workshop Carbon, Industrial CNC, Neon Cyberdeck, Nordic Frost, Tactical Olive, Clean Daylight, and CRT Terminal.

---

## Prerequisites (Before You Start)

1. **Assign Static IP Addresses to Your Printers:**
   Create a **DHCP reservation** (static IP) on your router for each printer (e.g. `192.168.1.51`, `192.168.1.52`) so their IP addresses never change after a reboot.
2. **Verify Moonraker & Fluidd Reachability:**
   From the machine where you plan to run the panel, confirm you can open each printer in a browser:
   - **QIDI Q2 defaults:** Fluidd on `http://<PRINTER_IP>:10088`, Moonraker API on `http://<PRINTER_IP>:7125`.
   - **Standard Klipper / Mainsail / Fluidd:** Web UI on port `80`, Moonraker on port `7125`.

---

## Part 1: Easy Setup (Recommended — Configure in Browser)

Choose this path if you want to be up and running in **under 2 minutes** without manually editing JSON or YAML files. Everything is configured through the built-in **Settings** screen in your browser.

### Easy Option A: Docker Compose (Server / Pi / NAS / PC)

Requires [Docker](https://docs.docker.com/get-docker/). No Python or `git` needed.

1. Download [`docker-compose.yml`](docker-compose.yml) into an empty folder:
   ```bash
   mkdir qidi-fleet-control && cd qidi-fleet-control
   curl -fsSLO https://raw.githubusercontent.com/Summoned8891/Qidi_Fleet_Control/main/docker-compose.yml
   ```
2. Start the container(s) you want:
   ```bash
   # Simplest: dashboard only (direct cameras, no Spoolman)
   docker compose up -d

   # With bundled go2rtc (camera offload) + bundled Spoolman (filament inventory):
   docker compose --profile go2rtc --profile spoolman up -d
   ```
3. Open **`http://localhost:8080`** (or `http://<SERVER_IP>:8080`), click **Configure Fleet Now**, and fill in:
   - Each printer's **Name** and **IP address** → click **Test Connection** to verify Moonraker responds (`OK`).
   - **Camera Mode:** `Direct MJPEG` (simplest) or `go2rtc WebRTC/MSE` (if you started with `--profile go2rtc` — `go2rtc.yaml` is generated automatically!).
   - **Spoolman Internal URL:**
     - If you started bundled Spoolman: enter `http://spoolman:8000`
     - If you already have Spoolman on your LAN: enter `http://<SPOOLMAN_IP>:7912`
     - If you don't use Spoolman: leave empty
4. Click **Save & Apply** — your dashboard loads immediately.
5. *(Only if using Spoolman)* Paste the 3-line `[spoolman]` block from [Step 5](#step-5-configure-spoolman--moonrakerconf-optional) into `moonraker.conf` on each printer.

### Easy Option B: Localhost on Your PC (No Docker)

Requires **Python 3.10+** (Windows, macOS, or Linux).

1. Clone or download this repository:
   ```bash
   git clone https://github.com/Summoned8891/Qidi_Fleet_Control.git
   cd Qidi_Fleet_Control
   ```
2. Launch the panel (automatically creates a local `.venv`, installs dependencies, and binds safely to `127.0.0.1:8080` so no firewall prompt appears):
   - **Windows:** double-click `start.bat` (or run `.\start.bat` in PowerShell)
   - **Linux / macOS:**
     ```bash
     chmod +x start.sh
     ./start.sh
     ```
3. Open **`http://127.0.0.1:8080`** in your browser, click **Configure Fleet Now**, add your printer IP(s), test connection, and click **Save & Apply**.

---

## Part 2: Advanced / Manual Setup (Full Control)

Choose this path if you prefer managing every configuration file manually, running behind a reverse proxy (Caddy/Nginx), building the Docker image yourself, or running as a Linux `systemd` service.

### Step 1: Directory Layout

```text
Qidi_Fleet_Control/
├── config/
│   ├── printers.json          # Printer fleet definitions
│   ├── settings.json          # Optional UI overrides (created by Web UI if used)
│   └── go2rtc/
│       └── go2rtc.yaml        # Camera stream definitions (if using go2rtc)
├── data/
│   └── timelapses/            # Archived .mp4/.mkv/.webm timelapses per printer
├── .env                       # Environment variables & Docker Compose profiles
└── docker-compose.yml
```

Create the folders and copy the example templates:

```bash
git clone https://github.com/Summoned8891/Qidi_Fleet_Control.git
cd Qidi_Fleet_Control
mkdir -p config/go2rtc data/timelapses
cp .env.example .env
cp printers.example.json config/printers.json
cp go2rtc.example.yaml config/go2rtc/go2rtc.yaml
```

### Step 2: Configure `config/printers.json`

Edit `config/printers.json` with your printers' static LAN IPs:

```json
{
  "printers": [
    {
      "id": "qidi_1",
      "name": "QIDI Q2 #1",
      "ip": "192.168.1.51",
      "ssh_user": "mks",
      "moonraker_port": 7125,
      "fluidd_port": 10088,
      "go2rtc_stream": "qidi_1",
      "camera_url": "http://192.168.1.51:10088/webcam/?action=stream"
    }
  ]
}
```

| Field | Required | Default | Description |
| --- | --- | --- | --- |
| `id` | Yes | `printer_N` | Unique URL-safe ID (letters, digits, `_`, `-`) |
| `name` | Yes | `QIDI Printer #N` | Display name shown on the card |
| `ip` | Yes | — | Static LAN IP or hostname of the printer |
| `moonraker_port` | No | `7125` | Moonraker HTTP port |
| `fluidd_port` | No | `10088` | Fluidd/Mainsail web UI port (`10088` on QIDI Q2, `80` on standard Klipper) |
| `ssh_user` | No | `mks` | SSH username for the SSH shortcut & on-demand process list |
| `go2rtc_stream` | No | Same as `id` | Stream name inside `config/go2rtc/go2rtc.yaml` |
| `camera_url` | No | `http://<ip>:<fluidd_port>/webcam/?action=stream` | Raw MJPEG camera URL |

*(Alternatively, instead of `config/printers.json`, you can define printers purely via environment variables: `PRINTER_1_NAME`, `PRINTER_1_IP`, `PRINTER_1_MOONRAKER_PORT`, `PRINTER_1_FLUIDD_PORT`, `PRINTER_2_IP`, etc.)*

### Step 3: Configure `.env`

Edit `.env` to control ports, integrations, and Docker Compose profiles:

| Variable | Default | Description |
| --- | --- | --- |
| `TZ` | `UTC` | Container timezone (e.g. `Europe/Warsaw`, `America/New_York`) |
| `APP_TITLE` | `QIDI Fleet Control` | Dashboard header title |
| `HOST_LABEL` | `Fleet Host` | Label shown on the host telemetry card |
| `PANEL_PORT` | `8080` | Host HTTP port |
| `BIND_HOST` | `127.0.0.1` | Bind address for local Python scripts (`0.0.0.0` to expose on LAN) |
| `CAMERA_MODE` | `direct` | `direct` (MJPEG from printer) or `go2rtc` (WebRTC/MSE offload) |
| `GO2RTC_PUBLIC_PORT` | `1984` | Public port for go2rtc streams |
| `GO2RTC_PUBLIC_URL` | *(empty)* | Optional full URL override (e.g. `https://fleet.example.lan/go2rtc`) |
| `SPOOLMAN_URL` | *(empty)* | Internal backend URL (`http://spoolman:8000` bundled, `http://<IP>:7912` external, or empty to disable) |
| `SPOOLMAN_PUBLIC_PORT` | `7912` | Public port for the Spoolman header link |
| `SPOOLMAN_PUBLIC_URL` | *(empty)* | Optional full browser URL override for Spoolman |
| `TIMELAPSE_ENABLED` | `true` | Enable periodic `.mp4`/`.mkv`/`.webm` archiving from Moonraker |
| `TIMELAPSE_HOST_DIR` | `./data/timelapses` | Host folder (or mounted USB drive path) for archived timelapses |
| `TIMELAPSE_SYNC_INTERVAL_SEC` | `300` | Sync interval in seconds |
| `TIMELAPSE_DELETE_SOURCE` | `false` | `false` = copy only; `true` = delete from printer after verified copy |
| `SSH_KEY_PATH` | `~/.ssh/id_ed25519` | Private key path for on-demand printer process inspection |
| `COMPOSE_PROFILES` | *(empty)* | Auto-enable Docker profiles on `docker compose up -d` (e.g. `go2rtc,spoolman`) |

### Step 4: Configure `go2rtc` & HTTPS Reverse Proxy (Optional)

If you use `CAMERA_MODE=go2rtc`, edit `config/go2rtc/go2rtc.yaml`:

```yaml
api:
  listen: ":1984"
  # Optional: protect the go2rtc API on your LAN
  # username: admin
  # password: change-me

streams:
  qidi_1:
    - http://192.168.1.51:10088/webcam/?action=stream
  qidi_2:
    - http://192.168.1.52:10088/webcam/?action=stream
```

**Using HTTPS via Caddy or Nginx?** To avoid browser mixed-content errors when loading go2rtc streams over HTTPS, proxy `/go2rtc/*` on the same domain to port `1984` (the frontend automatically uses `/go2rtc` when accessed over `https://`):

```caddyfile
klipper.your-private-vpn.example {
    handle_path /go2rtc/* {
        reverse_proxy localhost:1984
    }
    reverse_proxy localhost:8080
}
```

### Step 5: Configure Spoolman & `moonraker.conf` (Optional)

1. Choose one of three Spoolman modes in `.env`:
   - **Bundled Docker Spoolman:** set `COMPOSE_PROFILES=go2rtc,spoolman` and `SPOOLMAN_URL=http://spoolman:8000`
   - **Existing Spoolman Server:** set `SPOOLMAN_URL=http://<SPOOLMAN_IP>:7912` and `SPOOLMAN_PUBLIC_URL=http://<SPOOLMAN_IP>:7912` *(inside Docker, use the host LAN IP or `host.docker.internal:7912`, never `localhost`)*
   - **Disabled:** leave `SPOOLMAN_URL=` empty
2. On **each printer**, open **Fluidd -> Configuration -> `moonraker.conf`** and add (see [`examples/moonraker-spoolman.conf`](examples/moonraker-spoolman.conf)):
   ```ini
   [spoolman]
   server: http://<SPOOLMAN_HOST_IP>:7912
   sync_rate: 5
   ```
3. Save and restart Moonraker.
4. *(Optional for OrcaSlicer + QIDI Box)* In Spoolman, you can add a custom filament extra field named `orca_id` (e.g. `QFG90` for PETG, `QFL99` for PLA). When you assign a spool to a QIDI Box slot, QIDI Fleet Control writes both the spool's hex color and `orca_id` to Klipper's `save_variables`.
   - **Using OrcaSlicer with QIDI Box (with or without Spoolman)?** Follow [`docs/ORCASLICER_QIDI_BOX.md`](docs/ORCASLICER_QIDI_BOX.md) and install [`examples/orca_box_sync.cfg`](examples/orca_box_sync.cfg) on your QIDI Q2 so `T0`–`T3` slot switching works reliably every print.

### Step 6: Start with Docker (Linux Host Metrics / Build) or Pure Python

#### Docker (build locally or pull from GHCR)

```bash
# Standard start (uses COMPOSE_PROFILES from .env)
docker compose up -d --build

# On Linux servers, include physical host CPU/RAM/thermal/disk metrics:
docker compose -f docker-compose.yml -f docker-compose.linux-host.yml up -d --build
```

#### Pure Python (no Docker, no helper scripts)

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app:app --host 127.0.0.1 --port 8080
```

To expose a pure-Python instance to other devices on your trusted LAN (e.g. your phone), change `--host 127.0.0.1` to `--host 0.0.0.0`.

#### Optional: Auto-Start on Boot (Without Docker)

When running via `start.bat` or `start.sh`, the dashboard stops when you close the terminal or reboot your PC (unlike Docker, which uses `restart: unless-stopped`). Because auto-modifying OS startup entries from a script is bad practice, you can enable auto-start manually if desired:

- **Windows:** Press `Win + R`, type `shell:startup`, press Enter, and place a shortcut to `start.bat` inside that folder.
- **Linux (Raspberry Pi / mini PC without Docker):** Use the included [`examples/qidi-fleet-control.service`](examples/qidi-fleet-control.service) systemd template (`sudo cp` → `sudo systemctl enable --now qidi-fleet-control`).

---

## Updating & Rollback (Zero Data Loss)

Your configuration and data are strictly separated from application code and are **never overwritten** when updating:

- `./config/printers.json`, `./config/settings.json` & `./config/print_catalog.json` (your printers, names, layout, preferences, tags, and favorites)
- `./config/go2rtc/go2rtc.yaml` (your camera streams)
- `./data/timelapses/` (your archived timelapses)
- Docker volume `spoolman_data` (your Spoolman database)
- `.env` (your local environment variables)

Before any major update, you can also click **Settings -> Export Backup** to download a single `qidi-fleet-backup.json` file (which can be restored anytime via **Import Backup**). When a newer version introduces new config fields, QIDI Fleet Control automatically backs up your previous JSON (`*.bak`) and migrates it safely on startup.

### Option 1: Docker Compose (GHCR — Easy Setup)

```bash
docker compose pull
docker compose up -d
```

### Option 2: Docker Compose (Local Build from Git)

```bash
git pull
docker compose up -d --build
```

### Option 3: Localhost Python (Installed via `git clone`)

```bash
git pull
```
Then restart via `start.bat` (Windows) or `./start.sh` (Linux/macOS) — the launcher automatically installs any new packages from `requirements.txt`.

### Option 4: Localhost Python (Downloaded as `.zip` — No Git)

1. Download the latest `.zip` from [GitHub Releases](https://github.com/Summoned8891/Qidi_Fleet_Control/releases).
2. Extract and overwrite the application files (`app.py`, `VERSION`, `static/`, `requirements.txt`, `start.bat`, `start.sh`) inside your existing folder.
3. **Keep** your existing `config/`, `data/`, and `.env` — the release `.zip` does not contain them, so your settings stay intact.
4. Run `start.bat` / `./start.sh` (or `pip install -r requirements.txt` followed by `uvicorn`).

### Rolling Back to a Previous Version (Docker)

If you ever want to pin or roll back to a specific release tag (e.g. `0.1.0`), edit `image:` in `docker-compose.yml`:

```yaml
image: ghcr.io/summoned8891/qidi_fleet_control:0.1.0
```

Then run `docker compose pull && docker compose up -d`.

---

## Optional: Installing Klippain Shake&Tune

If Shake&Tune is **not** installed on a printer, QIDI Fleet Control detects this via Moonraker and **greys out** the Shake&Tune buttons on `/printer/{id}` while showing an informational banner.

To install the official [Klippain Shake&Tune](https://github.com/Frix-x/klippain-shaketune) plugin on your printer over SSH:

1. Copy [`scripts/install-shaketune.sh`](scripts/install-shaketune.sh) to the printer and run it:
   ```bash
   scp scripts/install-shaketune.sh mks@<PRINTER_IP>:~/
   ssh mks@<PRINTER_IP>
   chmod +x ~/install-shaketune.sh
   ./install-shaketune.sh
   ```
2. The script creates a `.tar.gz` backup of `~/printer_data/config` before invoking the official Klippain Shake&Tune installer (`Frix-x/klippain-shaketune`).
3. Verify `[shaketune]` is in `printer.cfg`, restart Klipper & Moonraker, and refresh `/printer/{id}` — the controls unlock automatically.

> [!WARNING]
> Compatibility with custom vendor Klipper forks (including QIDI firmware updates) depends on upstream Klippain Shake&Tune. Always keep a config backup and keep `FREQ_END <= 150 Hz` on 487 MB RAM boards.

---

## Optional: On-Demand Printer Process Inspection (SSH)

Inside **System & Resource Monitoring**, each printer card has a **Show Processes** button that runs `ps -eo pid,rss,%cpu,comm --sort=-rss | head -n 10` on demand over SSH.

1. Generate an SSH key on the Fleet Control host: `ssh-keygen -t ed25519`
2. Authorize it on each printer: `ssh-copy-id mks@<PRINTER_IP>`
3. In Docker on Linux, uncomment the SSH key mount in `docker-compose.linux-host.yml`. On localhost, `~/.ssh/id_ed25519` (or `SSH_KEY_PATH`) is used automatically.

Everything else in the dashboard works normally without SSH keys.

---

## Troubleshooting & FAQ

- **Printer shows `OFFLINE`:**
  - Verify Moonraker is reachable from the Fleet Control host: open `http://<PRINTER_IP>:7125/printer/info` in a browser or click **Test Connection** inside **Settings**.
- **Cameras don't load in `go2rtc` mode:**
  - Ensure `go2rtc` was started with `--profile go2rtc` and that `config/go2rtc/go2rtc.yaml` has streams matching your printer IDs (clicking **Save & Apply** in Settings automatically regenerates it).
- **Spoolman slot picker says "No spools found":**
  - Open Spoolman (`http://<HOST>:7912`) and create at least one vendor, filament, and spool first.
  - Check that `SPOOLMAN_URL` is reachable from the `fleet-control` container (`http://spoolman:8000` when bundled, or `http://<LAN_IP>:7912` when external).
- **Can I use this with non-QIDI Klipper printers (Voron, RatRig, Creality/Ender with Klipper, etc.)?**
  - Yes! All standard Moonraker/Klipper features (status, temperatures, fans, pause/resume/cancel/E-stop, homing/jogging, 3D bed mesh, Shake&Tune, Spoolman, telemetry, timelapses) work with any Moonraker printer. QIDI Box sections simply remain hidden when `box_extras` is not present.

---

## License

This project is licensed under the [MIT License](LICENSE).
