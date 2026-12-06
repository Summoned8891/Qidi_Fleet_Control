import asyncio
import json
import os
import platform
import re
import time
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import httpx
import psutil
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
VERSION_FILE = BASE_DIR / "VERSION"
APP_VERSION = VERSION_FILE.read_text(encoding="utf-8").strip() if VERSION_FILE.is_file() else "0.2.0"
CONFIG_SCHEMA_VERSION = 1

DEFAULT_SECTIONS: dict[str, bool] = {
    "cameras": True,
    "qidi_box": True,
    "light_fans": True,
    "recent_prints": True,
    "system_monitoring": True,
    "temperature_charts": True,
    "timelapses": True,
}
ALLOWED_UI_LAYOUTS = ("grid", "vertical")
ALLOWED_SPOOL_STYLES = ("ring", "ams", "cylinder", "bar", "compact")
ALLOWED_PRINT_TAGS = ("PROD", "TEST", "CAL", "WORK", "FUN")
ALLOWED_THUMB_EXTS = (".png", ".jpg", ".jpeg", ".webp")


def _load_dotenv_file(env_path: Path) -> None:
    """Minimal .env loader for local (non-Docker) runs without extra dependencies."""
    if not env_path.is_file():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1]
            if key and key not in os.environ:
                os.environ[key] = val
    except Exception:
        pass


_load_dotenv_file(BASE_DIR / ".env")


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        if val is None:
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        if val is None:
            return default
        return int(val)
    except (TypeError, ValueError):
        return default


# Config directory (mounted as ./config:/app/config in Docker so no single-file bind-mount issues occur)
CONFIG_DIR = Path(os.getenv("CONFIG_DIR", str(BASE_DIR / "config")))
PRINTERS_FILE = CONFIG_DIR / "printers.json"
SETTINGS_FILE = CONFIG_DIR / "settings.json"
PRINT_CATALOG_FILE = CONFIG_DIR / "print_catalog.json"
GO2RTC_CONFIG_FILE = CONFIG_DIR / "go2rtc" / "go2rtc.yaml"

# Polling & storage defaults
TIMELAPSE_DIR = Path(os.getenv("TIMELAPSE_DIR", str(BASE_DIR / "data" / "timelapses")))
TIMELAPSE_SYNC_INTERVAL = _env_int("TIMELAPSE_SYNC_INTERVAL_SEC", 300)
STATUS_POLL_INTERVAL = _env_float("STATUS_POLL_INTERVAL_SEC", 2.5)
TELEMETRY_POLL_INTERVAL = _env_float("TELEMETRY_POLL_INTERVAL_SEC", 10.0)
TELEMETRY_HISTORY_MAXLEN = _env_int("TELEMETRY_HISTORY_MAXLEN", 360)  # ~1 hour at 10s

# Linux host procfs/sysfs mounts (used inside Docker with docker-compose.linux-host.yml)
IS_LINUX = platform.system().lower() == "linux"
HOST_PROC = Path(os.getenv("HOST_PROC_DIR", "/host/proc"))
USE_LINUX_HOST_PROC = IS_LINUX and HOST_PROC.is_dir()
HOST_THERMAL = Path(os.getenv("HOST_THERMAL_DIR", "/host/sys/class/thermal"))
if not HOST_THERMAL.is_dir():
    HOST_THERMAL = Path("/sys/class/thermal")
HOST_DISK_PATH = Path(os.getenv("HOST_DISK_DIR", "/host/disk"))
if not HOST_DISK_PATH.is_dir():
    HOST_DISK_PATH = Path("/")

ALLOWED_VIDEO_EXTS = (".mp4", ".mkv", ".webm")
ORCA_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,32}$")
HEX_COLOR_RE = re.compile(r"^[0-9A-Fa-f]{6}$")
HOST_OR_IP_RE = re.compile(r"^[A-Za-z0-9._-]{1,253}$")

MOONRAKER_QUERY = (
    "print_stats&virtual_sdcard&display_status&extruder&heater_bed"
    "&heater_generic%20chamber&heater_generic%20heater_box1"
    "&box_extras&save_variables&output_pin%20caselight"
    "&fan_generic%20cooling_fan&fan_generic%20auxiliary_cooling_fan"
    "&fan_generic%20chamber_circulation_fan"
)

QIDI_DEFAULT_FILAMENT_IDS = [
    ("PETG", "QFG90"),
    ("PLA", "QFL99"),
    ("ASA", "QFB98"),
    ("ABS", "QFB99"),
    ("TPU", "QFU99"),
    ("PA", "QFN99"),
    ("PC", "QFC99"),
]

ALLOWED_FANS = {
    "cooling_fan": "Part Fan",
    "auxiliary_cooling_fan": "Aux Fan",
    "chamber_circulation_fan": "Chamber Fan",
}

SHAKETUNE_MACROS = {
    "shaketune_shaper": "AXES_SHAPER_CALIBRATION",
    "shaketune_belts": "COMPARE_BELTS_RESPONSES",
    "shaketune_vibrations": "CREATE_VIBRATIONS_PROFILE",
}


def _default_settings() -> dict[str, Any]:
    cam_mode = os.getenv("CAMERA_MODE", "direct").strip().lower()
    if cam_mode not in ("go2rtc", "direct"):
        cam_mode = "direct"
    ui_layout = os.getenv("UI_LAYOUT", "grid").strip().lower()
    if ui_layout not in ALLOWED_UI_LAYOUTS:
        ui_layout = "grid"
    spool_style = os.getenv("SPOOL_STYLE", "ring").strip().lower()
    if spool_style not in ALLOWED_SPOOL_STYLES:
        spool_style = "ring"
    return {
        "schema_version": CONFIG_SCHEMA_VERSION,
        "app_title": os.getenv("APP_TITLE", "QIDI Fleet Control").strip() or "QIDI Fleet Control",
        "host_label": os.getenv("HOST_LABEL", "Fleet Host").strip() or "Fleet Host",
        "camera_mode": cam_mode,
        "go2rtc_public_port": _env_int("GO2RTC_PUBLIC_PORT", 1984),
        "go2rtc_public_url": os.getenv("GO2RTC_PUBLIC_URL", "").strip().rstrip("/"),
        "spoolman_url": os.getenv("SPOOLMAN_URL", "").strip().rstrip("/"),
        "spoolman_public_port": _env_int("SPOOLMAN_PUBLIC_PORT", 7912),
        "spoolman_public_url": os.getenv("SPOOLMAN_PUBLIC_URL", "").strip().rstrip("/"),
        "timelapse_enabled": os.getenv("TIMELAPSE_ENABLED", "true").strip().lower() == "true",
        "timelapse_delete_source": os.getenv("TIMELAPSE_DELETE_SOURCE", "false").strip().lower() == "true",
        "ui_layout": ui_layout,
        "spool_style": spool_style,
        "sections": dict(DEFAULT_SECTIONS),
    }


def _backup_file_once(path: Path, suffix: str) -> None:
    try:
        if not path.is_file():
            return
        bak = path.with_name(f"{path.name}.{suffix}.bak")
        if not bak.exists():
            bak.write_bytes(path.read_bytes())
    except Exception:
        pass


def _normalize_sections(raw: Any) -> dict[str, bool]:
    out = dict(DEFAULT_SECTIONS)
    if isinstance(raw, dict):
        for key in out:
            if key in raw:
                out[key] = bool(raw[key])
    return out


def load_settings() -> dict[str, Any]:
    cfg = _default_settings()
    if SETTINGS_FILE.is_file():
        try:
            saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                old_ver = _safe_int(saved.get("schema_version"), 0)
                for key in cfg:
                    if key == "sections":
                        cfg["sections"] = _normalize_sections(saved.get("sections"))
                    elif key in saved and saved[key] is not None:
                        cfg[key] = saved[key]
                cfg["schema_version"] = CONFIG_SCHEMA_VERSION
                if old_ver < CONFIG_SCHEMA_VERSION:
                    _backup_file_once(SETTINGS_FILE, f"v{old_ver}")
                    try:
                        SETTINGS_FILE.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
                    except Exception:
                        pass
        except Exception as exc:
            print(f"[WARN] Failed to read {SETTINGS_FILE}: {exc}")
    if cfg["camera_mode"] not in ("go2rtc", "direct"):
        cfg["camera_mode"] = "direct"
    if cfg["ui_layout"] not in ALLOWED_UI_LAYOUTS:
        cfg["ui_layout"] = "grid"
    if cfg["spool_style"] not in ALLOWED_SPOOL_STYLES:
        cfg["spool_style"] = "ring"
    cfg["sections"] = _normalize_sections(cfg.get("sections"))
    cfg["spoolman_url"] = str(cfg["spoolman_url"] or "").strip().rstrip("/")
    cfg["spoolman_public_url"] = str(cfg["spoolman_public_url"] or "").strip().rstrip("/")
    cfg["go2rtc_public_url"] = str(cfg["go2rtc_public_url"] or "").strip().rstrip("/")
    return cfg


def _clean_ip(raw: str) -> str:
    val = raw.strip()
    if "://" in val:
        parsed = urlparse(val)
        val = parsed.hostname or ""
    val = val.split("/")[0].split(":")[0].strip()
    return val


def _normalize_printer(entry: dict[str, Any], fallback_idx: int) -> dict[str, Any] | None:
    ip = _clean_ip(str(entry.get("ip") or ""))
    if not ip or not HOST_OR_IP_RE.match(ip):
        return None
    raw_id = str(entry.get("id") or f"printer_{fallback_idx}").strip().lower()
    safe_id = "".join(ch if (ch.isalnum() or ch in ("_", "-")) else "_" for ch in raw_id) or f"printer_{fallback_idx}"
    moonraker_port = max(1, min(65535, int(entry.get("moonraker_port") or 7125)))
    fluidd_port = max(1, min(65535, int(entry.get("fluidd_port") or 10088)))
    camera_url = str(entry.get("camera_url") or "").strip()
    if not camera_url:
        camera_url = f"http://{ip}:{fluidd_port}/webcam/?action=stream"
    return {
        "id": safe_id,
        "name": str(entry.get("name") or f"QIDI Printer #{fallback_idx}").strip()[:64],
        "ip": ip,
        "ssh_user": str(entry.get("ssh_user") or "mks").strip()[:32],
        "moonraker_port": moonraker_port,
        "fluidd_port": fluidd_port,
        "go2rtc_stream": str(entry.get("go2rtc_stream") or safe_id).strip()[:64],
        "camera_url": camera_url,
    }


def load_printers() -> dict[str, dict[str, Any]]:
    """Load printers from config/printers.json, legacy printers.json, or PRINTER_<N>_* env vars."""
    printers: dict[str, dict[str, Any]] = {}
    candidates = []
    env_cfg = os.getenv("PRINTERS_CONFIG", "").strip()
    if env_cfg:
        candidates.append(Path(env_cfg))
    candidates.extend([PRINTERS_FILE, BASE_DIR / "printers.json"])

    for cfg_path in candidates:
        if cfg_path.is_file():
            try:
                raw = json.loads(cfg_path.read_text(encoding="utf-8"))
                old_ver = _safe_int(raw.get("schema_version"), 0) if isinstance(raw, dict) else 0
                items = raw.get("printers") if isinstance(raw, dict) else raw
                if isinstance(items, list):
                    for idx, item in enumerate(items, start=1):
                        if isinstance(item, dict):
                            norm = _normalize_printer(item, idx)
                            if norm:
                                printers[norm["id"]] = norm
                    if cfg_path == PRINTERS_FILE and old_ver < CONFIG_SCHEMA_VERSION:
                        _backup_file_once(PRINTERS_FILE, f"v{old_ver}")
                        try:
                            PRINTERS_FILE.write_text(
                                json.dumps(
                                    {"schema_version": CONFIG_SCHEMA_VERSION, "printers": list(printers.values())},
                                    ensure_ascii=False,
                                    indent=2,
                                )
                                + "\n",
                                encoding="utf-8",
                            )
                        except Exception:
                            pass
                    return printers
            except Exception as exc:
                print(f"[WARN] Failed to parse {cfg_path}: {exc}")

    for prefix in ("PRINTER", "QIDI"):
        for idx in range(1, 33):
            ip = os.getenv(f"{prefix}_{idx}_IP", "").strip()
            if not ip:
                continue
            entry = {
                "id": os.getenv(f"{prefix}_{idx}_ID", f"qidi_{idx}"),
                "name": os.getenv(f"{prefix}_{idx}_NAME", f"QIDI Q2 #{idx}"),
                "ip": ip,
                "ssh_user": os.getenv(f"{prefix}_{idx}_SSH_USER", "mks"),
                "moonraker_port": _env_int(f"{prefix}_{idx}_MOONRAKER_PORT", 7125),
                "fluidd_port": _env_int(f"{prefix}_{idx}_FLUIDD_PORT", 10088),
                "go2rtc_stream": os.getenv(f"{prefix}_{idx}_GO2RTC_STREAM", f"qidi_{idx}"),
                "camera_url": os.getenv(f"{prefix}_{idx}_CAMERA_URL", ""),
            }
            norm = _normalize_printer(entry, idx)
            if norm:
                printers[norm["id"]] = norm
        if printers:
            return printers

    return printers


SETTINGS: dict[str, Any] = load_settings()
PRINTERS: dict[str, dict[str, Any]] = load_printers()


def load_print_catalog() -> dict[str, dict[str, Any]]:
    if not PRINT_CATALOG_FILE.is_file():
        return {}
    try:
        raw = json.loads(PRINT_CATALOG_FILE.read_text(encoding="utf-8"))
        items = raw.get("items") if isinstance(raw, dict) else raw
        if not isinstance(items, dict):
            return {}
        out: dict[str, dict[str, Any]] = {}
        for fname, entry in items.items():
            if not isinstance(fname, str) or not isinstance(entry, dict):
                continue
            tag = str(entry.get("tag") or "").upper()
            if tag not in ALLOWED_PRINT_TAGS:
                tag = ""
            fav = bool(entry.get("favorite", False))
            if tag or fav:
                out[fname] = {"tag": tag, "favorite": fav}
        return out
    except Exception:
        return {}


def save_print_catalog() -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    PRINT_CATALOG_FILE.write_text(
        json.dumps({"schema_version": CONFIG_SCHEMA_VERSION, "items": PRINT_CATALOG}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


PRINT_CATALOG: dict[str, dict[str, Any]] = load_print_catalog()


def _public_config() -> dict[str, Any]:
    return {
        "app_version": APP_VERSION,
        "schema_version": CONFIG_SCHEMA_VERSION,
        "app_title": SETTINGS["app_title"],
        "host_label": SETTINGS["host_label"],
        "camera_mode": SETTINGS["camera_mode"],
        "go2rtc_port": SETTINGS["go2rtc_public_port"],
        "go2rtc_public_url": SETTINGS["go2rtc_public_url"],
        "spoolman_enabled": bool(SETTINGS["spoolman_url"]),
        "spoolman_port": SETTINGS["spoolman_public_port"],
        "spoolman_public_url": SETTINGS["spoolman_public_url"],
        "timelapse_enabled": bool(SETTINGS["timelapse_enabled"]),
        "timelapse_dir": str(TIMELAPSE_DIR),
        "timelapse_delete_source": bool(SETTINGS["timelapse_delete_source"]),
        "ui_layout": SETTINGS["ui_layout"],
        "spool_style": SETTINGS["spool_style"],
        "sections": SETTINGS["sections"],
    }


def _sync_go2rtc_yaml() -> bool:
    """Write config/go2rtc/go2rtc.yaml when go2rtc mode is enabled and directory is writable."""
    if SETTINGS["camera_mode"] != "go2rtc":
        return False
    try:
        GO2RTC_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# Auto-generated by QIDI Fleet Control",
            "api:",
            '  listen: ":1984"',
            "",
            "streams:",
        ]
        for p in PRINTERS.values():
            lines.append(f"  {p['go2rtc_stream']}:")
            lines.append(f"    - {p['camera_url']}")
        if not PRINTERS:
            lines.append("  # Add printers in QIDI Fleet Control Settings UI")
        GO2RTC_CONFIG_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return True
    except Exception:
        return False


class LightPayload(BaseModel):
    on: bool


class FanPayload(BaseModel):
    fan: str
    speed: float = Field(ge=0.0, le=1.0)


class SlotAssignPayload(BaseModel):
    spool_id: int | None = None


class BoxTempPayload(BaseModel):
    target: int = Field(ge=0, le=65)


class MotionJogPayload(BaseModel):
    axis: str
    delta: float = Field(ge=-100.0, le=100.0)


class CalibrationCommandPayload(BaseModel):
    command: str
    profile: str | None = None
    max_freq: int = Field(default=150, ge=40, le=150)


class PrinterConfigItem(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=64)
    ip: str = Field(min_length=1, max_length=253)
    moonraker_port: int = Field(default=7125, ge=1, le=65535)
    fluidd_port: int = Field(default=10088, ge=1, le=65535)
    ssh_user: str = Field(default="mks", max_length=32)
    go2rtc_stream: str | None = None
    camera_url: str | None = None


class SettingsSavePayload(BaseModel):
    app_title: str = Field(default="QIDI Fleet Control", min_length=1, max_length=80)
    host_label: str = Field(default="Fleet Host", min_length=1, max_length=64)
    camera_mode: str = Field(default="direct")
    go2rtc_public_port: int = Field(default=1984, ge=1, le=65535)
    go2rtc_public_url: str = Field(default="", max_length=255)
    spoolman_url: str = Field(default="", max_length=255)
    spoolman_public_port: int = Field(default=7912, ge=1, le=65535)
    spoolman_public_url: str = Field(default="", max_length=255)
    timelapse_enabled: bool = True
    timelapse_delete_source: bool = False
    ui_layout: str = Field(default="grid")
    spool_style: str = Field(default="ring")
    sections: dict[str, bool] | None = None
    printers: list[PrinterConfigItem] = Field(default_factory=list)


class UiPrefsPayload(BaseModel):
    ui_layout: str | None = None
    spool_style: str | None = None
    sections: dict[str, bool] | None = None


class ConfigImportPayload(BaseModel):
    settings: dict[str, Any] = Field(default_factory=dict)
    printers: list[PrinterConfigItem] = Field(default_factory=list)
    print_catalog: dict[str, Any] | None = None


class PrintMetaPayload(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    tag: str | None = None
    favorite: bool | None = None


class ReprintPayload(BaseModel):
    filename: str = Field(min_length=1, max_length=255)


class PrinterTestPayload(BaseModel):
    ip: str = Field(min_length=1, max_length=253)
    moonraker_port: int = Field(default=7125, ge=1, le=65535)


class RenamePrinterPayload(BaseModel):
    name: str = Field(min_length=1, max_length=48)


def parse_extra_str(extra: dict[str, Any] | None, key: str) -> str:
    if not isinstance(extra, dict):
        return ""
    raw = extra.get(key)
    if raw is None:
        return ""
    return str(raw).strip().strip('"').strip("'").strip()


def resolve_orca_filament_id(filament: dict[str, Any]) -> str:
    extra = filament.get("extra") or {}
    for key in ("orca_id", "orca_filament_id", "filament_id"):
        val = parse_extra_str(extra, key)
        if val and ORCA_ID_RE.match(val):
            return val
    material = str(filament.get("material") or "").upper()
    for token, qidi_code in QIDI_DEFAULT_FILAMENT_IDS:
        if token in material:
            return qidi_code
    return "QFL99"


async def fetch_all_spools(client: httpx.AsyncClient) -> dict[int, dict[str, Any]]:
    spoolman_url = SETTINGS["spoolman_url"]
    if not spoolman_url:
        return {}
    try:
        r = await client.get(f"{spoolman_url}/api/v1/spool", params={"allow_archived": "false"}, timeout=2.5)
        if r.status_code != 200:
            return {}
        out: dict[int, dict[str, Any]] = {}
        for item in r.json() or []:
            sid = int(item["id"])
            filament = item.get("filament") or {}
            vendor = (filament.get("vendor") or {}).get("name", "")
            raw_color = str(filament.get("color_hex") or "").lstrip("#").upper()
            color = raw_color[-6:] if len(raw_color) >= 6 and HEX_COLOR_RE.match(raw_color[-6:]) else ""
            out[sid] = {
                "id": sid,
                "name": filament.get("name") or f"Spool #{sid}",
                "vendor": vendor,
                "material": filament.get("material") or "",
                "color_hex": color,
                "remaining_weight": round(float(item.get("remaining_weight") or 0.0), 1),
                "orca_id": resolve_orca_filament_id(filament),
            }
        return out
    except Exception:
        return {}


def moonraker_base(printer: dict[str, Any]) -> str:
    return f"http://{printer['ip']}:{printer['moonraker_port']}"


async def fetch_spool_info(client: httpx.AsyncClient, printer: dict[str, Any]) -> dict[str, Any] | None:
    spoolman_url = SETTINGS["spoolman_url"]
    if not spoolman_url:
        return None
    try:
        r = await client.get(f"{moonraker_base(printer)}/server/spoolman/spool_id", timeout=2.0)
        if r.status_code != 200:
            return None
        spool_id = r.json().get("result", {}).get("spool_id")
        if not spool_id:
            return None
        sr = await client.get(f"{spoolman_url}/api/v1/spool/{spool_id}", timeout=2.0)
        if sr.status_code != 200:
            return {"id": spool_id}
        data = sr.json()
        filament = data.get("filament", {}) or {}
        vendor = (filament.get("vendor") or {}).get("name", "")
        raw_color = str(filament.get("color_hex") or "").lstrip("#").upper()
        color = raw_color[-6:] if len(raw_color) >= 6 and HEX_COLOR_RE.match(raw_color[-6:]) else ""
        return {
            "id": spool_id,
            "name": filament.get("name") or f"Spool #{spool_id}",
            "vendor": vendor,
            "material": filament.get("material", ""),
            "color_hex": color,
            "remaining_weight": round(float(data.get("remaining_weight") or 0.0), 1),
        }
    except Exception:
        return None


async def detect_shaketune(client: httpx.AsyncClient, printer: dict[str, Any]) -> dict[str, Any]:
    """Query Moonraker's registered G-code commands to check whether Shake&Tune is installed."""
    try:
        r = await client.get(f"{moonraker_base(printer)}/printer/gcode/help", timeout=2.5)
        if r.status_code != 200:
            return {"installed": False, "macros": []}
        commands = r.json().get("result") or {}
        upper_cmds = {str(k).upper() for k in commands.keys()}
        found = [macro for macro in SHAKETUNE_MACROS.values() if macro in upper_cmds]
        return {"installed": len(found) > 0, "macros": found}
    except Exception:
        return {"installed": False, "macros": []}


_LAST_SYNCED_SLOT: dict[str, tuple[str, int]] = {}


async def fetch_printer_status(
    client: httpx.AsyncClient, printer: dict[str, Any], spools_map: dict[int, dict[str, Any]]
) -> dict[str, Any]:
    base = moonraker_base(printer)
    result: dict[str, Any] = {
        "id": printer["id"],
        "name": printer["name"],
        "ip": printer["ip"],
        "ssh_user": printer["ssh_user"],
        "ssh_url": f"ssh://{printer['ssh_user']}@{printer['ip']}",
        "ssh_command": f"ssh {printer['ssh_user']}@{printer['ip']}",
        "fluidd_url": f"http://{printer['ip']}:{printer['fluidd_port']}",
        "go2rtc_stream": printer["go2rtc_stream"],
        "camera_url": printer["camera_url"],
        "online": False,
        "state": "offline",
        "filename": "",
        "progress": 0.0,
        "print_duration": 0.0,
        "eta_seconds": None,
        "temps": {},
        "spool": None,
        "caselight": False,
        "fans": [],
        "boxes": [],
    }
    try:
        resp = await client.get(f"{base}/printer/objects/query?{MOONRAKER_QUERY}", timeout=2.5)
        resp.raise_for_status()
        status = resp.json().get("result", {}).get("status", {})
    except Exception:
        return result

    print_stats = status.get("print_stats", {}) or {}
    virtual_sd = status.get("virtual_sdcard", {}) or {}
    display = status.get("display_status", {}) or {}

    progress = _safe_float(display.get("progress") or virtual_sd.get("progress"), 0.0)
    duration = _safe_float(print_stats.get("print_duration"), 0.0)
    state = str(print_stats.get("state") or "standby")

    eta = None
    if state == "printing" and progress > 0.01 and duration > 10:
        total_est = duration / progress
        eta = max(0.0, total_est - duration)

    temps: dict[str, Any] = {}
    for key, label in [
        ("extruder", "Nozzle"),
        ("heater_bed", "Bed"),
        ("heater_generic chamber", "Chamber"),
        ("heater_generic heater_box1", "QIDI Box"),
    ]:
        obj = status.get(key)
        if isinstance(obj, dict) and obj.get("temperature") is not None:
            temps[label] = {
                "actual": round(_safe_float(obj.get("temperature")), 1),
                "target": round(_safe_float(obj.get("target")), 1),
            }

    caselight_val = (status.get("output_pin caselight") or {}).get("value", 0)
    caselight = _safe_float(caselight_val, 0.0) > 0.0

    fans: list[dict[str, Any]] = []
    for fan_key, fan_label in ALLOWED_FANS.items():
        fan_obj = status.get(f"fan_generic {fan_key}")
        if isinstance(fan_obj, dict):
            fans.append(
                {
                    "key": fan_key,
                    "label": fan_label,
                    "speed": round(_safe_float(fan_obj.get("speed")) * 100),
                }
            )

    boxes: list[dict[str, Any]] = []
    save_vars = (status.get("save_variables") or {}).get("variables") or {}
    loaded_slot = ""
    try:
        box_extras = status.get("box_extras") or {}
        loaded_slot = str(box_extras.get("loaded_slot") or "")
        for idx, box in enumerate(box_extras.get("boxes") or []):
            if not isinstance(box, dict) or not box.get("is_online"):
                continue
            slots: list[dict[str, Any]] = []
            for s_idx, finfo in enumerate(box.get("filament_info") or []):
                finfo = finfo if isinstance(finfo, dict) else {}
                global_slot_idx = idx * 4 + s_idx
                slot_name = f"slot{global_slot_idx}"
                colors = finfo.get("color_rgb_str") or ["#64748b"]
                color_hex = colors[0] if isinstance(colors, list) and colors else "#64748b"
                inserted = bool(box.get(f"box_inserted_{s_idx}", 0))
                linked_spool_id = _safe_int(save_vars.get(f"spoolman_slot{global_slot_idx}"), 0)
                linked_spool = spools_map.get(linked_spool_id) if linked_spool_id > 0 else None
                slots.append(
                    {
                        "index": s_idx + 1,
                        "global_index": global_slot_idx,
                        "slot_name": slot_name,
                        "inserted": inserted,
                        "loaded": loaded_slot == slot_name,
                        "material": (linked_spool["material"] if linked_spool and linked_spool["material"] else None)
                        or finfo.get("filament_type")
                        or finfo.get("filament_str")
                        or "Unknown",
                        "vendor": (linked_spool["vendor"] if linked_spool else None)
                        or finfo.get("vendor_str")
                        or "",
                        "spool_name": linked_spool["name"] if linked_spool else "",
                        "remaining_weight": linked_spool["remaining_weight"] if linked_spool else None,
                        "spool_id": linked_spool_id if linked_spool_id > 0 else None,
                        "color": f"#{linked_spool['color_hex']}" if linked_spool and linked_spool["color_hex"] else color_hex,
                    }
                )
            box_heater_target = (temps.get("QIDI Box") or {}).get("target", 0.0) if idx == 0 else 0.0
            reported_target = round(_safe_float(box.get("box_target_temp")), 1)
            boxes.append(
                {
                    "index": idx + 1,
                    "humidity": box.get("aht20_humidity"),
                    "temp": round(_safe_float(box.get("aht20_temp")), 1),
                    "target_temp": reported_target if reported_target > 0 else box_heater_target,
                    "drying": bool(box.get("dry_state", 0)) or (reported_target > 0 or box_heater_target > 0),
                    "slots": slots,
                }
            )
    except Exception:
        boxes = []

    spool = await fetch_spool_info(client, printer)

    # Auto-sync Moonraker's active Spoolman spool_id only when the loaded slot or its mapping changes
    if SETTINGS["spoolman_url"] and loaded_slot.startswith("slot"):
        try:
            loaded_idx = int(loaded_slot.replace("slot", ""))
            mapped_spool_id = _safe_int(save_vars.get(f"spoolman_slot{loaded_idx}"), 0)
            prev_sync = _LAST_SYNCED_SLOT.get(printer["id"])
            if mapped_spool_id > 0 and prev_sync != (loaded_slot, mapped_spool_id):
                current_active_id = (spool or {}).get("id") or 0
                if mapped_spool_id != current_active_id:
                    sr = await client.post(
                        f"{base}/server/spoolman/spool_id",
                        json={"spool_id": mapped_spool_id},
                        timeout=2.0,
                    )
                    if sr.status_code == 200 and mapped_spool_id in spools_map:
                        spool = spools_map[mapped_spool_id]
                _LAST_SYNCED_SLOT[printer["id"]] = (loaded_slot, mapped_spool_id)
        except Exception:
            pass

    result.update(
        {
            "online": True,
            "state": state,
            "filename": print_stats.get("filename") or "",
            "progress": round(progress * 100, 1),
            "print_duration": round(duration),
            "eta_seconds": round(eta) if eta is not None else None,
            "temps": temps,
            "spool": spool,
            "caselight": caselight,
            "fans": fans,
            "boxes": boxes,
        }
    )
    return result


_TIMELAPSE_SYNC_LOCK = asyncio.Lock()


async def sync_timelapses_once() -> dict[str, Any]:
    if not SETTINGS["timelapse_enabled"]:
        return {"copied": [], "errors": ["Timelapse sync is disabled."]}
    if _TIMELAPSE_SYNC_LOCK.locked():
        return {"copied": [], "errors": ["Timelapse sync already in progress."]}

    async with _TIMELAPSE_SYNC_LOCK:
        copied: list[str] = []
        errors: list[str] = []
        try:
            TIMELAPSE_DIR.mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            return {"copied": copied, "errors": [f"Timelapse directory unavailable: {exc}"]}

        async with httpx.AsyncClient() as client:
            for pid, printer in list(PRINTERS.items()):
                base = moonraker_base(printer)
                try:
                    r = await client.get(f"{base}/server/files/list?root=timelapse", timeout=3.0)
                    if r.status_code != 200:
                        continue
                    files = r.json().get("result", []) or []
                    dest_dir = TIMELAPSE_DIR / pid
                    dest_dir.mkdir(parents=True, exist_ok=True)

                    for item in files:
                        rel_path = str(item.get("path") or "")
                        if not rel_path.lower().endswith(ALLOWED_VIDEO_EXTS):
                            continue
                        expected_size = _safe_int(item.get("size"), 0)
                        safe_name = Path(rel_path).name
                        dest_file = dest_dir / safe_name
                        if dest_file.exists() and dest_file.stat().st_size == expected_size and expected_size > 0:
                            continue

                        encoded_rel = quote(rel_path, safe="/")
                        dl_url = f"{base}/server/files/timelapse/{encoded_rel}"
                        tmp_file = dest_file.with_suffix(dest_file.suffix + ".part")
                        async with client.stream("GET", dl_url, timeout=120.0) as dl:
                            dl.raise_for_status()
                            with tmp_file.open("wb") as fh:
                                async for chunk in dl.aiter_bytes(chunk_size=131072):
                                    fh.write(chunk)

                        if tmp_file.stat().st_size > 0 and (expected_size == 0 or tmp_file.stat().st_size == expected_size):
                            tmp_file.replace(dest_file)
                            copied.append(f"{pid}/{safe_name}")
                            if SETTINGS["timelapse_delete_source"]:
                                await client.delete(f"{base}/server/files/timelapse/{encoded_rel}", timeout=5.0)
                        else:
                            tmp_file.unlink(missing_ok=True)
                            errors.append(f"{pid}/{safe_name}: size mismatch")
                except Exception as exc:
                    errors.append(f"{pid}: {exc}")
        return {"copied": copied, "errors": errors}


STATUS_CACHE: dict[str, Any] = {
    "printers": [],
    "config": _public_config(),
}

_PREV_HOST_CPU: tuple[int, int] | None = None
_PREV_HOST_NET: tuple[float, int, int] | None = None
_PREV_PRINTER_NET: dict[str, tuple[float, int, int]] = {}
_CALIBRATION_TASKS: dict[str, asyncio.Task[Any]] = {}

TELEMETRY_CACHE: dict[str, Any] = {
    "host": {"label": SETTINGS["host_label"], "current": {}, "disks": [], "top_processes": []},
    "host_history": deque(maxlen=TELEMETRY_HISTORY_MAXLEN),
    "printers": {pid: {"name": p["name"], "online": False, "current": {}} for pid, p in PRINTERS.items()},
    "printer_history": {pid: deque(maxlen=TELEMETRY_HISTORY_MAXLEN) for pid in PRINTERS},
    "temp_history": {pid: deque(maxlen=TELEMETRY_HISTORY_MAXLEN) for pid in PRINTERS},
}


def _reconcile_telemetry_printers() -> None:
    """Keep TELEMETRY_CACHE aligned when printers are added/edited/removed via Settings UI."""
    for pid, p in PRINTERS.items():
        if pid not in TELEMETRY_CACHE["printers"]:
            TELEMETRY_CACHE["printers"][pid] = {"name": p["name"], "online": False, "current": {}}
        else:
            TELEMETRY_CACHE["printers"][pid]["name"] = p["name"]
        TELEMETRY_CACHE["printer_history"].setdefault(pid, deque(maxlen=TELEMETRY_HISTORY_MAXLEN))
        TELEMETRY_CACHE["temp_history"].setdefault(pid, deque(maxlen=TELEMETRY_HISTORY_MAXLEN))

    for stale in [pid for pid in list(TELEMETRY_CACHE["printers"].keys()) if pid not in PRINTERS]:
        TELEMETRY_CACHE["printers"].pop(stale, None)
        TELEMETRY_CACHE["printer_history"].pop(stale, None)
        TELEMETRY_CACHE["temp_history"].pop(stale, None)
        _PREV_PRINTER_NET.pop(stale, None)
        _LAST_SYNCED_SLOT.pop(stale, None)


def _read_disk_usage(label: str, path: Path) -> dict[str, Any] | None:
    try:
        usage = psutil.disk_usage(str(path))
        return {
            "label": label,
            "used_gb": round(usage.used / (1024 ** 3), 2),
            "total_gb": round(usage.total / (1024 ** 3), 2),
            "free_gb": round(usage.free / (1024 ** 3), 2),
            "pct": round(float(usage.percent), 1),
        }
    except Exception:
        return None


def _read_linux_proc_top_processes(limit: int = 6) -> list[dict[str, Any]]:
    page_size = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
    procs: list[tuple[int, int, str]] = []
    try:
        for entry in HOST_PROC.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                statm = (entry / "statm").read_text().split()
                rss_bytes = int(statm[1]) * page_size
                if rss_bytes <= 0:
                    continue
                comm = (entry / "comm").read_text().strip()
                procs.append((rss_bytes, int(entry.name), comm))
            except Exception:
                continue
    except Exception:
        return []
    procs.sort(key=lambda x: x[0], reverse=True)
    return [
        {"pid": pid, "name": name, "ram_mb": round(rss / (1024 * 1024), 1)}
        for rss, pid, name in procs[:limit]
    ]


def _read_psutil_top_processes(limit: int = 6) -> list[dict[str, Any]]:
    procs: list[tuple[int, int, str]] = []
    for proc in psutil.process_iter(["pid", "name", "memory_info"]):
        try:
            mem = proc.info.get("memory_info")
            rss = int(mem.rss) if mem else 0
            if rss <= 0:
                continue
            procs.append((rss, int(proc.info["pid"]), str(proc.info.get("name") or "unknown")))
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    procs.sort(key=lambda x: x[0], reverse=True)
    return [
        {"pid": pid, "name": name, "ram_mb": round(rss / (1024 * 1024), 1)}
        for rss, pid, name in procs[:limit]
    ]


def collect_host_metrics() -> dict[str, Any]:
    global _PREV_HOST_CPU, _PREV_HOST_NET
    now = time.time()

    cpu_pct = 0.0
    ram_total_mb = 0.0
    ram_used_mb = 0.0
    ram_pct = 0.0
    load_1m: float | None = None
    uptime_sec = 0
    temp_c: float | None = None
    rx_kbps = 0.0
    tx_kbps = 0.0

    if USE_LINUX_HOST_PROC:
        try:
            parts = (HOST_PROC / "stat").read_text().splitlines()[0].split()[1:]
            nums = [int(x) for x in parts[:8]]
            idle = nums[3] + (nums[4] if len(nums) > 4 else 0)
            total = sum(nums)
            if _PREV_HOST_CPU is not None:
                dt = total - _PREV_HOST_CPU[0]
                di = idle - _PREV_HOST_CPU[1]
                if dt > 0:
                    cpu_pct = round(max(0.0, min(100.0, (1.0 - di / dt) * 100.0)), 1)
            _PREV_HOST_CPU = (total, idle)
        except Exception:
            pass

        try:
            mem: dict[str, int] = {}
            for line in (HOST_PROC / "meminfo").read_text().splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    mem[k.strip()] = int(v.strip().split()[0])
            total_kb = mem.get("MemTotal", 0)
            avail_kb = mem.get("MemAvailable", mem.get("MemFree", 0))
            used_kb = max(0, total_kb - avail_kb)
            ram_total_mb = round(total_kb / 1024.0, 1)
            ram_used_mb = round(used_kb / 1024.0, 1)
            ram_pct = round((used_kb / total_kb) * 100.0, 1) if total_kb > 0 else 0.0
        except Exception:
            pass

        try:
            load_1m = round(float((HOST_PROC / "loadavg").read_text().split()[0]), 2)
        except Exception:
            pass
        try:
            uptime_sec = int(float((HOST_PROC / "uptime").read_text().split()[0]))
        except Exception:
            pass

        try:
            temps: list[float] = []
            for tz in sorted(HOST_THERMAL.glob("thermal_zone*/temp")):
                try:
                    val = int(tz.read_text().strip())
                    if 5000 < val < 130000:
                        temps.append(val / 1000.0)
                except Exception:
                    continue
            if temps:
                temp_c = round(max(temps), 1)
        except Exception:
            pass

        try:
            rx_total = 0
            tx_total = 0
            for line in (HOST_PROC / "net/dev").read_text().splitlines()[2:]:
                if ":" not in line:
                    continue
                iface, rest = line.split(":", 1)
                iface = iface.strip()
                if iface.startswith(("veth", "docker", "br-", "lo")):
                    continue
                if iface.startswith(("en", "eth", "wl")):
                    cols = rest.split()
                    rx_total += int(cols[0])
                    tx_total += int(cols[8])
            if _PREV_HOST_NET is not None:
                dt = now - _PREV_HOST_NET[0]
                if dt > 0.5:
                    rx_kbps = round(max(0.0, (rx_total - _PREV_HOST_NET[1]) / 1024.0 / dt), 1)
                    tx_kbps = round(max(0.0, (tx_total - _PREV_HOST_NET[2]) / 1024.0 / dt), 1)
            _PREV_HOST_NET = (now, rx_total, tx_total)
        except Exception:
            pass

        top_procs = _read_linux_proc_top_processes(6)
        root_disk_path = HOST_DISK_PATH
    else:
        try:
            cpu_pct = round(float(psutil.cpu_percent(interval=None)), 1)
        except Exception:
            pass
        try:
            vm = psutil.virtual_memory()
            ram_total_mb = round(vm.total / (1024 * 1024), 1)
            ram_used_mb = round(vm.used / (1024 * 1024), 1)
            ram_pct = round(float(vm.percent), 1)
        except Exception:
            pass
        try:
            if hasattr(os, "getloadavg"):
                load_1m = round(float(os.getloadavg()[0]), 2)
        except Exception:
            pass
        try:
            uptime_sec = max(0, int(now - psutil.boot_time()))
        except Exception:
            pass
        try:
            if hasattr(psutil, "sensors_temperatures"):
                sensors = psutil.sensors_temperatures() or {}
                readings = [
                    float(entry.current)
                    for entries in sensors.values()
                    for entry in entries
                    if getattr(entry, "current", None) and 5.0 < entry.current < 130.0
                ]
                if readings:
                    temp_c = round(max(readings), 1)
        except Exception:
            pass
        try:
            net = psutil.net_io_counters()
            if net:
                if _PREV_HOST_NET is not None:
                    dt = now - _PREV_HOST_NET[0]
                    if dt > 0.5:
                        rx_kbps = round(max(0.0, (net.bytes_recv - _PREV_HOST_NET[1]) / 1024.0 / dt), 1)
                        tx_kbps = round(max(0.0, (net.bytes_sent - _PREV_HOST_NET[2]) / 1024.0 / dt), 1)
                _PREV_HOST_NET = (now, int(net.bytes_recv), int(net.bytes_sent))
        except Exception:
            pass

        top_procs = _read_psutil_top_processes(6)
        root_disk_path = Path(BASE_DIR.anchor or "/")

    sample = {
        "ts": int(now),
        "cpu_pct": cpu_pct,
        "ram_pct": ram_pct,
        "ram_used_mb": ram_used_mb,
        "ram_total_mb": ram_total_mb,
        "load_1m": load_1m,
        "uptime_sec": uptime_sec,
        "temp_c": temp_c,
        "rx_kbps": rx_kbps,
        "tx_kbps": tx_kbps,
    }

    disks: list[dict[str, Any]] = []
    root_disk = _read_disk_usage("System Disk", root_disk_path)
    if root_disk:
        disks.append(root_disk)
    if SETTINGS["timelapse_enabled"] and TIMELAPSE_DIR.exists():
        tl_disk = _read_disk_usage("Timelapse Storage", TIMELAPSE_DIR)
        if tl_disk and (not root_disk or tl_disk["total_gb"] != root_disk["total_gb"]):
            disks.append(tl_disk)

    TELEMETRY_CACHE["host"] = {
        "label": SETTINGS["host_label"],
        "current": sample,
        "disks": disks,
        "top_processes": top_procs,
    }
    TELEMETRY_CACHE["host_history"].append(sample)
    return sample


async def collect_printer_proc_stats(client: httpx.AsyncClient, printer: dict[str, Any]) -> None:
    pid = printer["id"]
    now = time.time()
    base = moonraker_base(printer)
    try:
        r = await client.get(f"{base}/machine/proc_stats", timeout=2.5)
        r.raise_for_status()
        res = r.json().get("result") or {}
        cpu_usage = res.get("system_cpu_usage") or {}
        cpu_pct = round(_safe_float(cpu_usage.get("cpu")), 1)
        cores = [
            round(_safe_float(cpu_usage[k]), 0)
            for k in sorted(cpu_usage.keys())
            if k.startswith("cpu") and k != "cpu"
        ]
        mr_stats = res.get("moonraker_stats") or []
        mr_last = mr_stats[-1] if mr_stats else {}
        moonraker_ram_mb = round(_safe_float(mr_last.get("memory")) / 1024.0, 1) if mr_last else None
        moonraker_cpu_pct = round(_safe_float(mr_last.get("cpu_usage")), 1) if mr_last else None
        mem = res.get("system_memory") or {}
        total_kb = _safe_float(mem.get("total"))
        avail_kb = _safe_float(mem.get("available"))
        used_kb = max(0.0, total_kb - avail_kb)
        ram_total_mb = round(total_kb / 1024.0, 1)
        ram_used_mb = round(used_kb / 1024.0, 1)
        ram_pct = round((used_kb / total_kb) * 100.0, 1) if total_kb > 0 else 0.0
        uptime_sec = _safe_int(res.get("system_uptime"))
        cpu_temp = res.get("cpu_temp")
        temp_c = round(_safe_float(cpu_temp), 1) if cpu_temp is not None else None

        rx_kbps = 0.0
        tx_kbps = 0.0
        net = res.get("network") or {}
        rx_total = 0
        tx_total = 0
        for iface, stats in net.items():
            if iface == "lo" or not isinstance(stats, dict):
                continue
            rx_total += _safe_int(stats.get("rx_bytes"))
            tx_total += _safe_int(stats.get("tx_bytes"))
        prev = _PREV_PRINTER_NET.get(pid)
        if prev is not None and (now - prev[0]) > 0.5:
            dt = now - prev[0]
            rx_kbps = round(max(0.0, (rx_total - prev[1]) / 1024.0 / dt), 1)
            tx_kbps = round(max(0.0, (tx_total - prev[2]) / 1024.0 / dt), 1)
        _PREV_PRINTER_NET[pid] = (now, rx_total, tx_total)

        sample = {
            "ts": int(now),
            "cpu_pct": cpu_pct,
            "cores": cores,
            "moonraker_ram_mb": moonraker_ram_mb,
            "moonraker_cpu_pct": moonraker_cpu_pct,
            "ram_pct": ram_pct,
            "ram_used_mb": ram_used_mb,
            "ram_total_mb": ram_total_mb,
            "uptime_sec": uptime_sec,
            "temp_c": temp_c,
            "rx_kbps": rx_kbps,
            "tx_kbps": tx_kbps,
        }
        TELEMETRY_CACHE["printers"][pid] = {"name": printer["name"], "online": True, "current": sample}
        TELEMETRY_CACHE["printer_history"][pid].append(sample)
    except Exception:
        TELEMETRY_CACHE["printers"][pid] = {"name": printer["name"], "online": False, "current": {}}


def record_temperature_snapshot() -> None:
    now = int(time.time())
    for p in STATUS_CACHE.get("printers") or []:
        pid = p.get("id")
        if pid not in TELEMETRY_CACHE["temp_history"] or not p.get("online"):
            continue
        temps = p.get("temps") or {}
        extruder_temp = temps.get("Nozzle") or temps.get("Extruder") or {}
        sample = {
            "ts": now,
            "extruder": extruder_temp.get("actual"),
            "extruder_target": extruder_temp.get("target"),
            "bed": (temps.get("Bed") or {}).get("actual"),
            "bed_target": (temps.get("Bed") or {}).get("target"),
            "chamber": (temps.get("Chamber") or {}).get("actual"),
            "box": (temps.get("QIDI Box") or {}).get("actual"),
        }
        TELEMETRY_CACHE["temp_history"][pid].append(sample)


async def refresh_telemetry_once() -> None:
    collect_host_metrics()
    record_temperature_snapshot()
    if not PRINTERS:
        return
    async with httpx.AsyncClient() as client:
        await asyncio.gather(*(collect_printer_proc_stats(client, p) for p in list(PRINTERS.values())))


async def telemetry_poll_loop() -> None:
    while True:
        try:
            await refresh_telemetry_once()
        except Exception:
            pass
        await asyncio.sleep(TELEMETRY_POLL_INTERVAL)


async def refresh_status_cache() -> dict[str, Any]:
    STATUS_CACHE["config"] = _public_config()
    if not PRINTERS:
        STATUS_CACHE["printers"] = []
        return STATUS_CACHE
    async with httpx.AsyncClient() as client:
        spools_map = await fetch_all_spools(client)
        printers = await asyncio.gather(
            *(fetch_printer_status(client, p, spools_map) for p in list(PRINTERS.values()))
        )
    STATUS_CACHE["printers"] = list(printers)
    return STATUS_CACHE


async def refresh_single_printer_cache(printer_id: str) -> None:
    printer = PRINTERS.get(printer_id)
    if not printer:
        return
    async with httpx.AsyncClient() as client:
        spools_map = await fetch_all_spools(client)
        updated = await fetch_printer_status(client, printer, spools_map)
    STATUS_CACHE["printers"] = [
        updated if p["id"] == printer_id else p for p in STATUS_CACHE["printers"]
    ]


async def status_poll_loop() -> None:
    while True:
        try:
            await refresh_status_cache()
        except Exception:
            pass
        await asyncio.sleep(STATUS_POLL_INTERVAL)


async def timelapse_background_loop() -> None:
    while True:
        await asyncio.sleep(TIMELAPSE_SYNC_INTERVAL)
        if SETTINGS["timelapse_enabled"] and PRINTERS:
            await sync_timelapses_once()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    psutil.cpu_percent(interval=None)
    _sync_go2rtc_yaml()
    await refresh_status_cache()
    await refresh_telemetry_once()
    poll_task = asyncio.create_task(status_poll_loop())
    telemetry_task = asyncio.create_task(telemetry_poll_loop())
    tl_task = asyncio.create_task(timelapse_background_loop())
    try:
        yield
    finally:
        poll_task.cancel()
        telemetry_task.cancel()
        tl_task.cancel()


app = FastAPI(title=SETTINGS["app_title"], lifespan=lifespan)


@app.middleware("http")
async def csrf_and_cache_middleware(request: Request, call_next):
    """Block cross-site POSTs (CSRF) and prevent stale static UI cache after updates."""
    if request.method in ("POST", "PUT", "DELETE", "PATCH") and request.url.path.startswith("/api/"):
        if request.headers.get("x-fleet-control") != "1":
            return JSONResponse(
                status_code=403,
                content={"detail": "Forbidden: missing X-Fleet-Control header"},
            )
        origin = request.headers.get("origin")
        host = request.headers.get("host")
        if origin and host:
            parsed = urlparse(origin)
            origin_host = parsed.netloc
            if origin_host and origin_host.lower() != host.lower():
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Forbidden: cross-origin request rejected"},
                )
    response = await call_next(request)
    if request.method == "GET" and (
        request.url.path == "/"
        or request.url.path.startswith("/static/")
        or request.url.path.startswith("/printer/")
    ):
        response.headers.setdefault("Cache-Control", "no-cache")
    return response


@app.get("/api/settings")
async def api_get_settings() -> dict[str, Any]:
    return {
        **SETTINGS,
        "printers": list(PRINTERS.values()),
    }


@app.post("/api/settings/test-printer")
async def api_test_printer(payload: PrinterTestPayload) -> dict[str, Any]:
    ip = _clean_ip(payload.ip)
    if not ip or not HOST_OR_IP_RE.match(ip):
        raise HTTPException(status_code=400, detail="Invalid IP address or hostname")
    url = f"http://{ip}:{payload.moonraker_port}/printer/info"
    try:
        async with httpx.AsyncClient() as client:
            r = await client.get(url, timeout=3.0)
            r.raise_for_status()
            info = r.json().get("result") or {}
            return {
                "ok": True,
                "ip": ip,
                "hostname": info.get("hostname") or "",
                "state": info.get("state") or "ready",
                "software_version": info.get("software_version") or "",
            }
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not reach Moonraker at {ip}:{payload.moonraker_port}: {exc}") from exc


async def _apply_and_persist_config(
    new_settings: dict[str, Any], new_printers: dict[str, dict[str, Any]], backup_tag: str | None = None
) -> dict[str, Any]:
    if backup_tag:
        _backup_file_once(PRINTERS_FILE, backup_tag)
        _backup_file_once(SETTINGS_FILE, backup_tag)
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        PRINTERS_FILE.write_text(
            json.dumps(
                {"schema_version": CONFIG_SCHEMA_VERSION, "printers": list(new_printers.values())},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        SETTINGS_FILE.write_text(json.dumps(new_settings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to write config directory ({CONFIG_DIR}): {exc}") from exc

    SETTINGS.clear()
    SETTINGS.update(new_settings)
    PRINTERS.clear()
    PRINTERS.update(new_printers)
    _reconcile_telemetry_printers()
    go2rtc_updated = _sync_go2rtc_yaml()
    await refresh_status_cache()

    return {
        "ok": True,
        "printers_count": len(PRINTERS),
        "go2rtc_updated": go2rtc_updated,
        "config": _public_config(),
    }


@app.post("/api/settings")
async def api_save_settings(payload: SettingsSavePayload) -> dict[str, Any]:
    cam_mode = payload.camera_mode.strip().lower()
    if cam_mode not in ("go2rtc", "direct"):
        raise HTTPException(status_code=400, detail="camera_mode must be 'go2rtc' or 'direct'")
    ui_layout = payload.ui_layout.strip().lower()
    if ui_layout not in ALLOWED_UI_LAYOUTS:
        raise HTTPException(status_code=400, detail="ui_layout must be 'grid' or 'vertical'")
    spool_style = payload.spool_style.strip().lower()
    if spool_style not in ALLOWED_SPOOL_STYLES:
        raise HTTPException(status_code=400, detail=f"spool_style must be one of {ALLOWED_SPOOL_STYLES}")

    new_printers: dict[str, dict[str, Any]] = {}
    used_ids: set[str] = set()
    for idx, item in enumerate(payload.printers, start=1):
        norm = _normalize_printer(item.model_dump(), idx)
        if not norm:
            raise HTTPException(status_code=400, detail=f"Invalid IP/hostname for printer #{idx}")
        pid = norm["id"]
        if pid in used_ids:
            pid = f"{pid}_{idx}"
            norm["id"] = pid
            norm["go2rtc_stream"] = pid
        used_ids.add(pid)
        new_printers[pid] = norm

    new_settings = {
        "schema_version": CONFIG_SCHEMA_VERSION,
        "app_title": payload.app_title.strip() or "QIDI Fleet Control",
        "host_label": payload.host_label.strip() or "Fleet Host",
        "camera_mode": cam_mode,
        "go2rtc_public_port": payload.go2rtc_public_port,
        "go2rtc_public_url": payload.go2rtc_public_url.strip().rstrip("/"),
        "spoolman_url": payload.spoolman_url.strip().rstrip("/"),
        "spoolman_public_port": payload.spoolman_public_port,
        "spoolman_public_url": payload.spoolman_public_url.strip().rstrip("/"),
        "timelapse_enabled": bool(payload.timelapse_enabled),
        "timelapse_delete_source": bool(payload.timelapse_delete_source),
        "ui_layout": ui_layout,
        "spool_style": spool_style,
        "sections": _normalize_sections(payload.sections if payload.sections is not None else SETTINGS["sections"]),
    }
    return await _apply_and_persist_config(new_settings, new_printers)


@app.post("/api/settings/ui")
async def api_update_ui_prefs(payload: UiPrefsPayload) -> dict[str, Any]:
    new_settings = dict(SETTINGS)
    if payload.ui_layout is not None:
        val = payload.ui_layout.strip().lower()
        if val not in ALLOWED_UI_LAYOUTS:
            raise HTTPException(status_code=400, detail="Invalid ui_layout")
        new_settings["ui_layout"] = val
    if payload.spool_style is not None:
        val = payload.spool_style.strip().lower()
        if val not in ALLOWED_SPOOL_STYLES:
            raise HTTPException(status_code=400, detail="Invalid spool_style")
        new_settings["spool_style"] = val
    if payload.sections is not None:
        new_settings["sections"] = _normalize_sections(payload.sections)
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(new_settings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to persist UI preferences: {exc}") from exc
    SETTINGS.clear()
    SETTINGS.update(new_settings)
    STATUS_CACHE["config"] = _public_config()
    return {"ok": True, "config": _public_config()}


@app.get("/api/config/export")
async def api_export_config() -> Response:
    bundle = {
        "app_version": APP_VERSION,
        "schema_version": CONFIG_SCHEMA_VERSION,
        "exported_at": int(time.time()),
        "settings": SETTINGS,
        "printers": list(PRINTERS.values()),
        "print_catalog": PRINT_CATALOG,
    }
    return Response(
        content=json.dumps(bundle, ensure_ascii=False, indent=2) + "\n",
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="qidi-fleet-backup.json"',
            "Cache-Control": "no-store",
        },
    )


@app.post("/api/config/import")
async def api_import_config(payload: ConfigImportPayload) -> dict[str, Any]:
    # 1. Validate all printers first so an invalid payload never half-applies print_catalog
    new_printers: dict[str, dict[str, Any]] = {}
    used_ids: set[str] = set()
    for idx, item in enumerate(payload.printers, start=1):
        norm = _normalize_printer(item.model_dump(), idx)
        if not norm:
            raise HTTPException(status_code=400, detail=f"Invalid IP/hostname for printer #{idx}")
        pid = norm["id"]
        if pid in used_ids:
            pid = f"{pid}_{idx}"
            norm["id"] = pid
            norm["go2rtc_stream"] = pid
        used_ids.add(pid)
        new_printers[pid] = norm

    # 2. Validate & coerce imported settings strictly via SettingsSavePayload
    raw_s = payload.settings if isinstance(payload.settings, dict) else {}
    def _to_bool(val: Any, default: bool) -> bool:
        if isinstance(val, bool):
            return val
        if isinstance(val, str):
            return val.strip().lower() in ("1", "true", "yes", "on")
        return default

    try:
        validated = SettingsSavePayload(
            app_title=str(raw_s.get("app_title") or "QIDI Fleet Control").strip() or "QIDI Fleet Control",
            host_label=str(raw_s.get("host_label") or "Fleet Host").strip() or "Fleet Host",
            camera_mode=str(raw_s.get("camera_mode") or "direct").strip().lower(),
            go2rtc_public_port=_safe_int(raw_s.get("go2rtc_public_port"), 1984),
            go2rtc_public_url=str(raw_s.get("go2rtc_public_url") or "").strip().rstrip("/"),
            spoolman_url=str(raw_s.get("spoolman_url") or "").strip().rstrip("/"),
            spoolman_public_port=_safe_int(raw_s.get("spoolman_public_port"), 7912),
            spoolman_public_url=str(raw_s.get("spoolman_public_url") or "").strip().rstrip("/"),
            timelapse_enabled=_to_bool(raw_s.get("timelapse_enabled"), True),
            timelapse_delete_source=_to_bool(raw_s.get("timelapse_delete_source"), False),
            ui_layout=str(raw_s.get("ui_layout") or "grid").strip().lower(),
            spool_style=str(raw_s.get("spool_style") or "ring").strip().lower(),
            sections=_normalize_sections(raw_s.get("sections")),
            printers=[],
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid settings in backup: {exc}") from exc

    base = {
        "schema_version": CONFIG_SCHEMA_VERSION,
        "app_title": validated.app_title,
        "host_label": validated.host_label,
        "camera_mode": validated.camera_mode if validated.camera_mode in ("go2rtc", "direct") else "direct",
        "go2rtc_public_port": validated.go2rtc_public_port,
        "go2rtc_public_url": validated.go2rtc_public_url,
        "spoolman_url": validated.spoolman_url,
        "spoolman_public_port": validated.spoolman_public_port,
        "spoolman_public_url": validated.spoolman_public_url,
        "timelapse_enabled": validated.timelapse_enabled,
        "timelapse_delete_source": validated.timelapse_delete_source,
        "ui_layout": validated.ui_layout if validated.ui_layout in ALLOWED_UI_LAYOUTS else "grid",
        "spool_style": validated.spool_style if validated.spool_style in ALLOWED_SPOOL_STYLES else "ring",
        "sections": _normalize_sections(validated.sections),
    }

    # 3. Apply print_catalog only after printers & settings validated cleanly
    if isinstance(payload.print_catalog, dict):
        restored: dict[str, dict[str, Any]] = {}
        for fname, entry in payload.print_catalog.items():
            if not isinstance(fname, str) or not isinstance(entry, dict):
                continue
            tag = str(entry.get("tag") or "").upper()
            if tag not in ALLOWED_PRINT_TAGS:
                tag = ""
            fav = bool(entry.get("favorite", False))
            if tag or fav:
                restored[fname] = {"tag": tag, "favorite": fav}
        _backup_file_once(PRINT_CATALOG_FILE, "pre-import")
        PRINT_CATALOG.clear()
        PRINT_CATALOG.update(restored)
        try:
            save_print_catalog()
        except Exception:
            pass

    return await _apply_and_persist_config(base, new_printers, backup_tag="pre-import")


@app.get("/api/nettest/ping")
async def api_nettest_ping() -> Response:
    return Response(
        content=f'{{"ok":true,"ts":{time.time():.6f}}}',
        media_type="application/json",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/nettest/download")
async def api_nettest_download(mb: int = Query(default=2, ge=1, le=5)) -> Response:
    payload = os.urandom(mb * 1024 * 1024)
    return Response(
        content=payload,
        media_type="application/octet-stream",
        headers={
            "Cache-Control": "no-store, no-transform",
            "Content-Encoding": "identity",
        },
    )


@app.post("/api/nettest/upload")
async def api_nettest_upload(request: Request) -> dict[str, Any]:
    total = 0
    max_bytes = 6 * 1024 * 1024
    async for chunk in request.stream():
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(status_code=413, detail="Payload too large")
    return {"ok": True, "bytes": total}


@app.post("/api/printer/{printer_id}/rename")
async def api_printer_rename(printer_id: str, payload: RenamePrinterPayload) -> dict[str, Any]:
    printer = PRINTERS.get(printer_id)
    if not printer:
        raise HTTPException(status_code=404, detail="Unknown printer")
    new_name = payload.name.strip()
    if not new_name:
        raise HTTPException(status_code=400, detail="Name cannot be empty")
    printer["name"] = new_name
    if printer_id in TELEMETRY_CACHE["printers"]:
        TELEMETRY_CACHE["printers"][printer_id]["name"] = new_name
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        PRINTERS_FILE.write_text(
            json.dumps(
                {"schema_version": CONFIG_SCHEMA_VERSION, "printers": list(PRINTERS.values())},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to persist printer name: {exc}") from exc
    await refresh_single_printer_cache(printer_id)
    return {"ok": True, "id": printer_id, "name": new_name}


@app.get("/api/printer/{printer_id}/processes")
async def api_printer_processes(printer_id: str) -> dict[str, Any]:
    printer = PRINTERS.get(printer_id)
    if not printer:
        raise HTTPException(status_code=404, detail="Unknown printer")

    default_key = Path.home() / ".ssh" / "id_ed25519"
    ssh_key = Path(os.getenv("SSH_KEY_PATH", str(default_key)))
    if not ssh_key.is_file():
        raise HTTPException(
            status_code=503,
            detail=f"SSH key not found ({ssh_key}). Configure SSH_KEY_PATH to inspect printer processes.",
        )

    target = f"{printer['ssh_user']}@{printer['ip']}"
    cmd = [
        "ssh",
        "-i", str(ssh_key),
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=4",
        "-o", "StrictHostKeyChecking=accept-new",
        target,
        "ps -eo pid,rss,%cpu,comm --sort=-rss | head -n 10",
    ]
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=6.0)
    except asyncio.TimeoutError:
        raise HTTPException(status_code=504, detail="SSH connection timed out")
    except FileNotFoundError:
        raise HTTPException(status_code=500, detail="ssh binary not installed on host")

    if proc.returncode != 0:
        err = stderr.decode(errors="replace").strip().splitlines()
        msg = err[-1] if err else f"SSH exit code {proc.returncode}"
        raise HTTPException(status_code=502, detail=f"SSH failed ({msg}). Run ssh-copy-id {target} first.")

    processes: list[dict[str, Any]] = []
    for line in stdout.decode(errors="replace").splitlines()[1:]:
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        try:
            processes.append({
                "pid": int(parts[0]),
                "ram_mb": round(int(parts[1]) / 1024.0, 1),
                "cpu_pct": round(float(parts[2]), 1),
                "name": parts[3].strip(),
            })
        except ValueError:
            continue
    return {"ok": True, "printer": printer_id, "processes": processes}


@app.get("/api/telemetry")
async def api_telemetry() -> dict[str, Any]:
    return {
        "host": {
            **TELEMETRY_CACHE["host"],
            "history": list(TELEMETRY_CACHE["host_history"]),
        },
        "printers": {
            pid: {
                **TELEMETRY_CACHE["printers"][pid],
                "history": list(TELEMETRY_CACHE["printer_history"][pid]),
            }
            for pid in PRINTERS
            if pid in TELEMETRY_CACHE["printers"]
        },
        "temperatures": {
            pid: {
                "name": PRINTERS[pid]["name"],
                "history": list(TELEMETRY_CACHE["temp_history"][pid]),
            }
            for pid in PRINTERS
            if pid in TELEMETRY_CACHE["temp_history"]
        },
    }


@app.get("/api/status")
async def api_status() -> dict[str, Any]:
    STATUS_CACHE["config"] = _public_config()
    return STATUS_CACHE


@app.get("/api/spools")
async def api_spools() -> dict[str, Any]:
    if not SETTINGS["spoolman_url"]:
        return {"enabled": False, "spools": []}
    async with httpx.AsyncClient() as client:
        spools_map = await fetch_all_spools(client)
    return {"enabled": True, "spools": sorted(spools_map.values(), key=lambda s: s["id"])}


@app.post("/api/printer/{printer_id}/slot/{slot_index}")
async def api_assign_slot(printer_id: str, slot_index: int, payload: SlotAssignPayload) -> dict[str, Any]:
    printer = PRINTERS.get(printer_id)
    if not printer:
        raise HTTPException(status_code=404, detail="Unknown printer")
    if not SETTINGS["spoolman_url"] and payload.spool_id is not None:
        raise HTTPException(status_code=400, detail="Spoolman is disabled in configuration")
    if slot_index < 0 or slot_index > 15:
        raise HTTPException(status_code=400, detail="Invalid slot index")

    async with httpx.AsyncClient() as client:
        if payload.spool_id is None:
            gcode = f"SAVE_VARIABLE VARIABLE=spoolman_slot{slot_index} VALUE=0"
        else:
            spools_map = await fetch_all_spools(client)
            spool = spools_map.get(payload.spool_id)
            if not spool:
                raise HTTPException(status_code=404, detail="Spool not found in Spoolman")

            lines = [f"SAVE_VARIABLE VARIABLE=spoolman_slot{slot_index} VALUE={int(spool['id'])}"]
            hex_color = spool["color_hex"][-6:] if len(spool["color_hex"]) >= 6 else ""
            if HEX_COLOR_RE.match(hex_color):
                lines.append(f"SAVE_VARIABLE VARIABLE=color_slot{slot_index} VALUE=\"['{hex_color}']\"")
            orca_id = spool["orca_id"]
            if orca_id and ORCA_ID_RE.match(orca_id):
                lines.append(f"SAVE_VARIABLE VARIABLE=filament_slot{slot_index} VALUE=\"'{orca_id}'\"")
                lines.append(f"SAVE_VARIABLE VARIABLE=vendor_slot{slot_index} VALUE=0")
            gcode = "\n".join(lines)

        try:
            r = await client.post(
                f"{moonraker_base(printer)}/printer/gcode/script",
                params={"script": gcode},
                timeout=5.0,
            )
            r.raise_for_status()
            _LAST_SYNCED_SLOT.pop(printer_id, None)
            await refresh_single_printer_cache(printer_id)
            return {"ok": True, "printer": printer_id, "slot": slot_index, "spool_id": payload.spool_id}
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Moonraker error: {exc}") from exc


@app.post("/api/printer/{printer_id}/action/{action}")
async def api_printer_action(printer_id: str, action: str) -> dict[str, Any]:
    printer = PRINTERS.get(printer_id)
    if not printer:
        raise HTTPException(status_code=404, detail="Unknown printer")

    endpoints = {
        "pause": "/printer/print/pause",
        "resume": "/printer/print/resume",
        "cancel": "/printer/print/cancel",
        "emergency_stop": "/printer/emergency_stop",
    }
    path = endpoints.get(action)
    if not path:
        raise HTTPException(status_code=400, detail="Unsupported action")

    async with httpx.AsyncClient() as client:
        try:
            r = await client.post(f"{moonraker_base(printer)}{path}", timeout=5.0)
            r.raise_for_status()
            await refresh_single_printer_cache(printer_id)
            return {"ok": True, "printer": printer_id, "action": action}
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Moonraker error: {exc}") from exc


@app.post("/api/printer/{printer_id}/light")
async def api_printer_light(printer_id: str, payload: LightPayload) -> dict[str, Any]:
    printer = PRINTERS.get(printer_id)
    if not printer:
        raise HTTPException(status_code=404, detail="Unknown printer")
    val = 1 if payload.on else 0
    gcode = f"SET_PIN PIN=caselight VALUE={val}"
    async with httpx.AsyncClient() as client:
        try:
            r = await client.post(
                f"{moonraker_base(printer)}/printer/gcode/script",
                params={"script": gcode},
                timeout=5.0,
            )
            r.raise_for_status()
            await refresh_single_printer_cache(printer_id)
            return {"ok": True, "caselight": payload.on}
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Moonraker error: {exc}") from exc


@app.post("/api/printer/{printer_id}/fan")
async def api_printer_fan(printer_id: str, payload: FanPayload) -> dict[str, Any]:
    printer = PRINTERS.get(printer_id)
    if not printer:
        raise HTTPException(status_code=404, detail="Unknown printer")
    if payload.fan not in ALLOWED_FANS:
        raise HTTPException(status_code=400, detail="Unsupported fan")
    gcode = f"SET_FAN_SPEED FAN={payload.fan} SPEED={payload.speed:.2f}"
    async with httpx.AsyncClient() as client:
        try:
            r = await client.post(
                f"{moonraker_base(printer)}/printer/gcode/script",
                params={"script": gcode},
                timeout=5.0,
            )
            r.raise_for_status()
            await refresh_single_printer_cache(printer_id)
            return {"ok": True, "fan": payload.fan, "speed": payload.speed}
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Moonraker error: {exc}") from exc


@app.post("/api/printer/{printer_id}/box-temp")
async def api_printer_box_temp(printer_id: str, payload: BoxTempPayload) -> dict[str, Any]:
    printer = PRINTERS.get(printer_id)
    if not printer:
        raise HTTPException(status_code=404, detail="Unknown printer")
    gcode = f"SET_HEATER_TEMPERATURE HEATER=heater_box1 TARGET={payload.target}"
    async with httpx.AsyncClient() as client:
        try:
            r = await client.post(
                f"{moonraker_base(printer)}/printer/gcode/script",
                params={"script": gcode},
                timeout=5.0,
            )
            r.raise_for_status()
            await refresh_single_printer_cache(printer_id)
            return {"ok": True, "printer": printer_id, "target": payload.target}
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Moonraker error: {exc}") from exc


def _extract_required_slots(metadata: dict[str, Any]) -> list[dict[str, Any]]:
    raw_types = str(metadata.get("filament_type") or "")
    types = [t.strip() for t in raw_types.split(";") if t.strip()]
    raw_colors = metadata.get("preset_colours") or []
    colors = [str(c).strip() for c in raw_colors] if isinstance(raw_colors, list) else []
    raw_exts = metadata.get("used_extruders") or []
    exts = [_safe_int(x, -1) for x in raw_exts] if isinstance(raw_exts, list) else []
    exts = [x for x in exts if 0 <= x <= 15]

    out: list[dict[str, Any]] = []
    if exts:
        for ext_idx in exts:
            mat = types[ext_idx] if ext_idx < len(types) else (types[0] if types else "")
            col = colors[ext_idx] if ext_idx < len(colors) else ""
            out.append({"slot_index": ext_idx, "slot_num": ext_idx + 1, "material": mat, "color": col})
    elif types:
        out.append({"slot_index": None, "slot_num": None, "material": types[0], "color": colors[0] if colors else ""})
    return out


def _pick_best_thumbnail(metadata: dict[str, Any]) -> str:
    thumbs = metadata.get("thumbnails") or []
    if not isinstance(thumbs, list) or not thumbs:
        return ""
    valid = [
        t for t in thumbs
        if isinstance(t, dict) and str(t.get("relative_path") or "").lower().endswith(ALLOWED_THUMB_EXTS)
    ]
    if not valid:
        return ""
    # Prefer medium-to-large thumbnails (>= 96px wide), closest to 200px
    large = [t for t in valid if _safe_int(t.get("width"), 0) >= 96]
    pool = large if large else valid
    pool.sort(key=lambda t: abs(_safe_int(t.get("width"), 0) - 200))
    return str(pool[0].get("relative_path") or "").lstrip("/")


@app.get("/api/prints/history")
async def api_prints_history(limit: int = Query(default=60, ge=5, le=200)) -> dict[str, Any]:
    if not PRINTERS:
        return {"items": [], "tags": list(ALLOWED_PRINT_TAGS), "printers": []}

    printer_states = {p["id"]: p.get("state", "offline") for p in STATUS_CACHE.get("printers") or []}

    async def _fetch_one(client: httpx.AsyncClient, printer: dict[str, Any]) -> list[dict[str, Any]]:
        pid = printer["id"]
        base = moonraker_base(printer)
        try:
            r = await client.get(
                f"{base}/server/history/list",
                params={"limit": min(150, limit * 2), "order": "desc"},
                timeout=3.5,
            )
            if r.status_code != 200:
                return []
            jobs = r.json().get("result", {}).get("jobs") or []
        except Exception:
            return []

        dedup: dict[str, dict[str, Any]] = {}
        for job in jobs:
            if not isinstance(job, dict):
                continue
            fname = str(job.get("filename") or "").strip()
            if not fname:
                continue
            if fname in dedup:
                dedup[fname]["run_count"] += 1
                continue

            meta = job.get("metadata") or {}
            thumb_rel = _pick_best_thumbnail(meta)
            # If filename is inside a subfolder, relative_path may be relative to that subfolder
            if thumb_rel and "/" in fname and not thumb_rel.startswith(str(Path(fname).parent.as_posix()) + "/"):
                parent = Path(fname).parent.as_posix()
                if parent and parent != ".":
                    thumb_rel = f"{parent}/{thumb_rel}"

            cat = PRINT_CATALOG.get(fname) or {}
            p_state = printer_states.get(pid, "offline")
            dedup[fname] = {
                "key": f"{pid}::{fname}",
                "printer_id": pid,
                "printer_name": printer["name"],
                "printer_state": p_state,
                "filename": fname,
                "display_name": Path(fname).name,
                "status": str(job.get("status") or "unknown"),
                "start_time": _safe_float(job.get("start_time"), 0.0),
                "print_duration": round(_safe_float(job.get("print_duration"), 0.0)),
                "filament_weight_g": round(_safe_float(meta.get("filament_weight_total")), 1)
                if meta.get("filament_weight_total") is not None
                else None,
                "exists": bool(job.get("exists", False)),
                "can_reprint": bool(job.get("exists", False)) and p_state in ("standby", "complete", "cancelled", "error"),
                "required_slots": _extract_required_slots(meta),
                "thumb_url": f"/api/printer/{quote(pid)}/gcode-thumb?path={quote(thumb_rel, safe='/')}" if thumb_rel else "",
                "tag": cat.get("tag", ""),
                "favorite": bool(cat.get("favorite", False)),
                "run_count": 1,
            }
        return list(dedup.values())

    async with httpx.AsyncClient() as client:
        batches = await asyncio.gather(*(_fetch_one(client, p) for p in list(PRINTERS.values())))

    items = [item for batch in batches for item in batch]
    items.sort(key=lambda x: x["start_time"], reverse=True)
    return {
        "items": items[:limit],
        "tags": list(ALLOWED_PRINT_TAGS),
        "printers": [{"id": p["id"], "name": p["name"]} for p in PRINTERS.values()],
    }


@app.get("/api/printer/{printer_id}/gcode-thumb")
async def api_gcode_thumb(printer_id: str, path: str = Query(...)) -> Response:
    printer = PRINTERS.get(printer_id)
    if not printer:
        raise HTTPException(status_code=404, detail="Unknown printer")
    clean = path.lstrip("/")
    if not clean or ".." in clean or "\\" in clean or not clean.lower().endswith(ALLOWED_THUMB_EXTS):
        raise HTTPException(status_code=400, detail="Invalid thumbnail path")

    url = f"{moonraker_base(printer)}/server/files/gcodes/{quote(clean, safe='/')}"
    async with httpx.AsyncClient() as client:
        try:
            r = await client.get(url, timeout=5.0)
            r.raise_for_status()
            ctype = r.headers.get("content-type", "image/png")
            return Response(
                content=r.content,
                media_type=ctype,
                headers={"Cache-Control": "public, max-age=3600"},
            )
        except Exception as exc:
            raise HTTPException(status_code=404, detail=f"Thumbnail unavailable: {exc}") from exc


@app.post("/api/prints/meta")
async def api_prints_meta(payload: PrintMetaPayload) -> dict[str, Any]:
    fname = payload.filename.strip()
    if not fname or ".." in fname:
        raise HTTPException(status_code=400, detail="Invalid filename")
    current = dict(PRINT_CATALOG.get(fname) or {"tag": "", "favorite": False})
    if payload.tag is not None:
        tag = payload.tag.strip().upper()
        if tag and tag not in ALLOWED_PRINT_TAGS:
            raise HTTPException(status_code=400, detail=f"Tag must be one of {ALLOWED_PRINT_TAGS}")
        current["tag"] = tag
    if payload.favorite is not None:
        current["favorite"] = bool(payload.favorite)

    if current["tag"] or current["favorite"]:
        PRINT_CATALOG[fname] = current
    else:
        PRINT_CATALOG.pop(fname, None)

    try:
        save_print_catalog()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to save print catalog: {exc}") from exc
    return {"ok": True, "filename": fname, **current}


@app.post("/api/printer/{printer_id}/reprint")
async def api_printer_reprint(printer_id: str, payload: ReprintPayload) -> dict[str, Any]:
    printer = PRINTERS.get(printer_id)
    if not printer:
        raise HTTPException(status_code=404, detail="Unknown printer")
    fname = payload.filename.strip()
    if not fname or ".." in fname or "\n" in fname or "\r" in fname:
        raise HTTPException(status_code=400, detail="Invalid filename")

    async with httpx.AsyncClient() as client:
        st = await assert_not_printing(client, printer)
        p_state = str((st.get("print_stats") or {}).get("state") or "")
        if p_state == "paused":
            raise HTTPException(status_code=409, detail="Blocked: printer has a paused print")
        try:
            r = await client.post(
                f"{moonraker_base(printer)}/printer/print/start",
                params={"filename": fname},
                timeout=10.0,
            )
            r.raise_for_status()
            await refresh_single_printer_cache(printer_id)
            return {"ok": True, "printer": printer_id, "filename": fname}
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Moonraker failed to start print: {exc}") from exc


@app.get("/api/timelapses")
async def api_timelapses() -> dict[str, Any]:
    if not SETTINGS["timelapse_enabled"]:
        return {"enabled": False, "items": [], "delete_source": False, "dir": str(TIMELAPSE_DIR)}
    items: list[dict[str, Any]] = []
    if TIMELAPSE_DIR.exists():
        found: list[tuple[float, str, Path]] = []
        for pid in PRINTERS:
            pdir = TIMELAPSE_DIR / pid
            if not pdir.is_dir():
                continue
            for path in pdir.iterdir():
                if path.is_file() and path.suffix.lower() in ALLOWED_VIDEO_EXTS:
                    try:
                        found.append((path.stat().st_mtime, pid, path))
                    except OSError:
                        continue
        found.sort(key=lambda x: x[0], reverse=True)
        for _mtime, pid, path in found[:30]:
            stat = path.stat()
            items.append(
                {
                    "name": path.name,
                    "printer": pid,
                    "size_mb": round(stat.st_size / (1024 * 1024), 2),
                    "url": f"/timelapse-files/{quote(pid)}/{quote(path.name)}",
                }
            )
    return {
        "enabled": True,
        "items": items,
        "delete_source": bool(SETTINGS["timelapse_delete_source"]),
        "dir": str(TIMELAPSE_DIR),
    }


@app.get("/timelapse-files/{printer_id}/{filename}")
async def serve_timelapse_file(printer_id: str, filename: str) -> FileResponse:
    if not SETTINGS["timelapse_enabled"]:
        raise HTTPException(status_code=404, detail="Timelapse archive is disabled")
    if printer_id not in PRINTERS:
        raise HTTPException(status_code=404, detail="Unknown printer")
    if "/" in filename or "\\" in filename or ".." in filename or not filename.lower().endswith(ALLOWED_VIDEO_EXTS):
        raise HTTPException(status_code=400, detail="Invalid filename")
    root = TIMELAPSE_DIR.resolve()
    target = (root / printer_id / filename).resolve()
    if root not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(str(target))


@app.post("/api/timelapses/sync")
async def api_timelapses_sync() -> dict[str, Any]:
    return await sync_timelapses_once()


STATIC_DIR = BASE_DIR / "static"
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/api/printer/{printer_id}/calibration")
async def api_printer_calibration(printer_id: str) -> dict[str, Any]:
    printer = PRINTERS.get(printer_id)
    if not printer:
        raise HTTPException(status_code=404, detail="Unknown printer")

    base = moonraker_base(printer)
    async with httpx.AsyncClient() as client:
        try:
            q_resp = await client.get(
                f"{base}/printer/objects/query?toolhead&gcode_move&bed_mesh&print_stats",
                timeout=3.0,
            )
            q_resp.raise_for_status()
            st = q_resp.json().get("result", {}).get("status", {})
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Printer offline: {exc}") from exc

        shaketune_info = await detect_shaketune(client, printer)

        shaketune_files: list[dict[str, Any]] = []
        try:
            f_resp = await client.get(f"{base}/server/files/list?root=config", timeout=3.0)
            if f_resp.status_code == 200:
                for item in f_resp.json().get("result", []) or []:
                    path = str(item.get("path") or "")
                    if path.startswith("ShakeTune_results/") and path.lower().endswith(".png"):
                        parts = path.split("/")
                        category = parts[1] if len(parts) >= 3 else "other"
                        shaketune_files.append(
                            {
                                "path": path,
                                "name": parts[-1],
                                "category": category,
                                "modified": item.get("modified", 0),
                                "url": f"/api/printer/{quote(printer_id)}/shaketune/image?path={quote(path, safe='/')}",
                            }
                        )
                shaketune_files.sort(key=lambda x: x["modified"], reverse=True)
        except Exception:
            pass

    th = st.get("toolhead") or {}
    gm = st.get("gcode_move") or {}
    bm = st.get("bed_mesh") or {}
    ps = st.get("print_stats") or {}

    return {
        "printer": {
            "id": printer["id"],
            "name": printer["name"],
            "ip": printer["ip"],
            "ssh_user": printer["ssh_user"],
            "ssh_url": f"ssh://{printer['ssh_user']}@{printer['ip']}",
            "ssh_command": f"ssh {printer['ssh_user']}@{printer['ip']}",
            "fluidd_url": f"http://{printer['ip']}:{printer['fluidd_port']}",
        },
        "state": str(ps.get("state") or "standby"),
        "toolhead": {
            "position": [round(_safe_float(v), 2) for v in (th.get("position") or [0, 0, 0, 0])[:3]],
            "gcode_position": [round(_safe_float(v), 2) for v in (gm.get("gcode_position") or [0, 0, 0, 0])[:3]],
            "homed_axes": str(th.get("homed_axes") or ""),
        },
        "bed_mesh": {
            "profile_name": bm.get("profile_name") or "",
            "mesh_min": bm.get("mesh_min") or [0, 0],
            "mesh_max": bm.get("mesh_max") or [0, 0],
            "mesh_matrix": bm.get("mesh_matrix") or [],
            "probed_matrix": bm.get("probed_matrix") or [],
            "profiles": {
                k: {
                    "points": (v or {}).get("points") or [],
                    "mesh_params": (v or {}).get("mesh_params") or {},
                }
                for k, v in (bm.get("profiles") or {}).items()
            },
        },
        "shaketune": shaketune_info,
        "shaketune_files": shaketune_files[:30],
    }


@app.get("/api/printer/{printer_id}/shaketune/image")
async def api_shaketune_image(printer_id: str, path: str = Query(...)) -> Response:
    printer = PRINTERS.get(printer_id)
    if not printer:
        raise HTTPException(status_code=404, detail="Unknown printer")
    if not path.startswith("ShakeTune_results/") or not path.lower().endswith(".png") or ".." in path:
        raise HTTPException(status_code=400, detail="Invalid Shake&Tune image path")

    url = f"{moonraker_base(printer)}/server/files/config/{quote(path, safe='/')}"
    async with httpx.AsyncClient() as client:
        try:
            r = await client.get(url, timeout=10.0)
            r.raise_for_status()
            return Response(content=r.content, media_type="image/png")
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Image fetch failed: {exc}") from exc


async def assert_not_printing(client: httpx.AsyncClient, printer: dict[str, Any]) -> dict[str, Any]:
    r = await client.get(f"{moonraker_base(printer)}/printer/objects/query?print_stats&toolhead", timeout=2.5)
    r.raise_for_status()
    st = r.json().get("result", {}).get("status", {})
    state = str((st.get("print_stats") or {}).get("state") or "")
    if state == "printing":
        raise HTTPException(status_code=409, detail="Blocked: printer is currently printing")
    return st


@app.post("/api/printer/{printer_id}/jog")
async def api_printer_jog(printer_id: str, payload: MotionJogPayload) -> dict[str, Any]:
    printer = PRINTERS.get(printer_id)
    if not printer:
        raise HTTPException(status_code=404, detail="Unknown printer")
    axis = payload.axis.upper()
    if axis not in ("X", "Y", "Z"):
        raise HTTPException(status_code=400, detail="Axis must be X, Y, or Z")

    feedrate = 600 if axis == "Z" else 6000
    gcode = (
        "SAVE_GCODE_STATE NAME=fleet_jog\n"
        "G91\n"
        f"G0 {axis}{payload.delta:+.2f} F{feedrate}\n"
        "RESTORE_GCODE_STATE NAME=fleet_jog"
    )

    async with httpx.AsyncClient() as client:
        st = await assert_not_printing(client, printer)
        homed = str((st.get("toolhead") or {}).get("homed_axes") or "").lower()
        if axis.lower() not in homed:
            raise HTTPException(status_code=409, detail=f"Blocked: axis {axis} is not homed yet. Run Home first.")
        try:
            r = await client.post(
                f"{moonraker_base(printer)}/printer/gcode/script",
                params={"script": gcode},
                timeout=15.0,
            )
            r.raise_for_status()
            return {"ok": True, "gcode": gcode}
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Jog failed: {exc}") from exc


@app.post("/api/printer/{printer_id}/calibrate")
async def api_printer_calibrate(printer_id: str, payload: CalibrationCommandPayload) -> dict[str, Any]:
    printer = PRINTERS.get(printer_id)
    if not printer:
        raise HTTPException(status_code=404, detail="Unknown printer")

    cmd = payload.command
    safe_freq = min(150, max(40, int(payload.max_freq)))

    if cmd == "home_all":
        gcode = "G28"
    elif cmd == "home_xy":
        gcode = "G28 X Y"
    elif cmd == "home_z":
        gcode = "G28 Z"
    elif cmd == "motors_off":
        gcode = "M84"
    elif cmd == "bed_mesh_calibrate":
        gcode = "G28\nBED_MESH_CALIBRATE"
    elif cmd == "bed_mesh_clear":
        gcode = "BED_MESH_CLEAR"
    elif cmd == "bed_mesh_load":
        if not payload.profile or not payload.profile.replace("_", "").replace("-", "").isalnum():
            raise HTTPException(status_code=400, detail="Invalid profile name")
        gcode = f"BED_MESH_PROFILE LOAD={payload.profile}"
    elif cmd == "save_config":
        gcode = "SAVE_CONFIG"
    elif cmd == "shaketune_shaper":
        gcode = f"G28\nAXES_SHAPER_CALIBRATION FREQ_END={safe_freq}"
    elif cmd == "shaketune_belts":
        gcode = f"G28\nCOMPARE_BELTS_RESPONSES FREQ_END={safe_freq}"
    elif cmd == "shaketune_vibrations":
        gcode = "G28\nCREATE_VIBRATIONS_PROFILE"
    else:
        raise HTTPException(status_code=400, detail="Unsupported calibration command")

    async with httpx.AsyncClient() as client:
        await assert_not_printing(client, printer)

        if cmd in SHAKETUNE_MACROS:
            st_info = await detect_shaketune(client, printer)
            if SHAKETUNE_MACROS[cmd] not in st_info["macros"]:
                raise HTTPException(
                    status_code=400,
                    detail="Shake&Tune is not installed on this printer. See README for installation instructions.",
                )

        long_running = cmd in ("bed_mesh_calibrate", "shaketune_shaper", "shaketune_belts", "shaketune_vibrations")
        if long_running:
            existing = _CALIBRATION_TASKS.get(printer_id)
            if existing and not existing.done():
                raise HTTPException(status_code=409, detail="A calibration routine is already running on this printer.")

            async def _run_bg(url: str, script: str) -> None:
                try:
                    async with httpx.AsyncClient() as bg_client:
                        await bg_client.post(url, params={"script": script}, timeout=600.0)
                except Exception:
                    pass

            task = asyncio.create_task(_run_bg(f"{moonraker_base(printer)}/printer/gcode/script", gcode))
            _CALIBRATION_TASKS[printer_id] = task
            return {"ok": True, "started": True, "gcode": gcode}

        try:
            r = await client.post(
                f"{moonraker_base(printer)}/printer/gcode/script",
                params={"script": gcode},
                timeout=30.0,
            )
            r.raise_for_status()
            return {"ok": True, "gcode": gcode}
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Command failed: {exc}") from exc


@app.get("/printer/{printer_id}")
async def printer_page(printer_id: str) -> FileResponse:
    if printer_id not in PRINTERS:
        raise HTTPException(status_code=404, detail="Unknown printer")
    return FileResponse(str(STATIC_DIR / "printer.html"))


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))
