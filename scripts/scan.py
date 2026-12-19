#!/usr/bin/env python3
"""
Local, read-only scanner for Tech Stack Wrapped.

Reads only aggregate usage metadata (token counts, timestamps, model names,
app focus durations, and /Applications metadata). Never reads prompt text,
code, or credentials, and never sends anything over the network.
"""

from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import platform
import plistlib
import re
import sqlite3
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
PRICING_PATH = SKILL_ROOT / "references" / "pricing.json"

OS_HELPER_APPS = {
    "finder",
    "loginwindow",
    "system settings",
    "system preferences",
    "universalcontrol",
    "universal control",
    "spotlight",
    "dock",
    "windowserver",
    "control center",
    "notification center",
    "screensaverengine",
    "user notification center",
    "usernotificationcenter",
    "coreautha",
    "securityagent",
    "installer",
    "archive utility",
    "preview",
    "activity monitor",
    "terminal",
    "screencaptureui",
    "systemuiserver",
    "textinputmenuagent",
    "webkit",
    "plugin-container",
    "screen sharing",
    "explorer",
    "cmd",
    "conhost",
    "rundll32",
    "mmc",
    "msiexec",
    "taskmgr",
    "regedit",
    "control",
    "searchhost",
    "shellexperiencehost",
    "startmenuexperiencehost",
    "applicationframehost",
    "lockapp",
    "systemsettings",
}

COMMON_GAME_NAMES = {
    "steam",
    "epic games launcher",
    "riot client",
    "battle.net",
    "gog galaxy",
    "minecraft",
    "league of legends",
    "cyberpunk 2077",
    "project zomboid",
    "oxygen not included",
    "baldur's gate 3",
    "factorio",
    "stardew valley",
    "hades",
    "hades ii",
    "balatro",
    "hollow knight",
    "elden ring",
    "world of warcraft",
    "dota 2",
    "counter-strike 2",
    "valorant",
    "civilization vi",
    "civilization vii",
    "rimworld",
    "terraria",
    "slay the spire",
    "subnautica",
    "no man's sky",
    "roblox",
    "geforce now",
    "crossover",
    "whisky",
}

COMMON_GAME_COMPACT = {re.sub(r"[^a-z0-9]+", "", n.lower()) for n in COMMON_GAME_NAMES}


def is_known_game(name: str, bundle_id: str = "", category: str = "") -> bool:
    low = name.lower().strip()
    compact = re.sub(r"[^a-z0-9]+", "", low)
    return (
        low in COMMON_GAME_NAMES
        or compact in COMMON_GAME_COMPACT
        or "games" in category.lower()
        or any(h in bundle_id.lower() for h in GAME_BUNDLE_HINTS)
    )

GAME_BUNDLE_HINTS = (
    "com.valvesoftware.",
    "com.riotgames.",
    "com.blizzard.",
    "com.epicgames.",
    "com.cdprojektred.",
    "unity.",
    ".game",
)


def parse_period(period: str) -> tuple[dt.date | None, dt.date | None, str]:
    today = dt.date.today()
    p = period.strip().lower()
    if p == "all":
        return None, None, "All time"
    if re.fullmatch(r"\d{4}", p):
        year = int(p)
        start = dt.date(year, 1, 1)
        end = min(dt.date(year, 12, 31), today) if year == today.year else dt.date(year, 12, 31)
        return start, end, str(year)
    m = re.fullmatch(r"(\d+)d", p)
    if m:
        days = int(m.group(1))
        start = today - dt.timedelta(days=max(days - 1, 0))
        return start, today, f"Last {days} days"
    if ".." in p:
        a, b = p.split("..", 1)
        start = dt.date.fromisoformat(a.strip())
        end = dt.date.fromisoformat(b.strip())
        return start, end, f"{start.isoformat()} to {end.isoformat()}"
    raise ValueError(f"Unsupported --period '{period}'. Use a year (e.g. 2026), Nd (e.g. 30d), 'all', or YYYY-MM-DD..YYYY-MM-DD.")


def in_range(day: dt.date | None, start: dt.date | None, end: dt.date | None) -> bool:
    if day is None:
        return True
    if start and day < start:
        return False
    if end and day > end:
        return False
    return True


def parse_iso_date(val: Any) -> dt.date | None:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        ts = float(val)
        if ts > 1e12:
            ts /= 1000.0
        try:
            return dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).date()
        except Exception:
            return None
    if isinstance(val, str):
        s = val.strip()
        if len(s) >= 10:
            try:
                return dt.date.fromisoformat(s[:10])
            except Exception:
                return None
    return None


def load_pricing() -> dict[str, Any]:
    if PRICING_PATH.exists():
        with PRICING_PATH.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    return {"models": {}, "provider_fallbacks": {}, "common_plans": {}}


def canonical_model_key(raw: str) -> str:
    s = (raw or "").strip().lower()
    if not s or s.startswith("<"):
        return ""
    # Strip provider prefixes like "anthropic/" or "openai/"
    if "/" in s:
        s = s.rsplit("/", 1)[-1]
    # Strip trailing date stamp like -20251001 or -2026-03-01
    s = re.sub(r"-\d{8}$", "", s)
    s = re.sub(r"-\d{4}-\d{2}-\d{2}$", "", s)
    s = re.sub(r"-free$", "", s)
    s = re.sub(r":\d+k$", "", s)
    return s


def infer_provider(model_key: str, source_hint: str = "") -> str:
    m = model_key.lower()
    if "claude" in m or "anthropic" in m:
        return "Anthropic"
    if m.startswith(("gpt", "o1", "o3", "o4")) or "codex" in m or "openai" in m:
        return "OpenAI"
    if "gemini" in m or "gemma" in m:
        return "Google"
    if "grok" in m:
        return "xAI"
    if "deepseek" in m:
        return "DeepSeek"
    if "kimi" in m or "moonshot" in m:
        return "Moonshot"
    if "qwen" in m:
        return "Qwen"
    if "llama" in m:
        return "Meta"
    if source_hint:
        return source_hint
    return "Other"


def pretty_model_name(model_key: str, pricing: dict[str, Any]) -> str:
    entry = pricing.get("models", {}).get(model_key)
    if entry and entry.get("display"):
        return entry["display"]
    # Try prefix match in pricing table
    for k, v in pricing.get("models", {}).items():
        if model_key.startswith(k) and v.get("display"):
            return v["display"]
    parts = re.split(r"[-_]+", model_key)
    out = []
    for p in parts:
        if p in ("gpt", "ai"):
            out.append(p.upper())
        elif re.fullmatch(r"o\d+", p):
            out.append(p)
        elif p == "deepseek":
            out.append("DeepSeek")
        elif p:
            out.append(p.capitalize())
    joined = " ".join(out) if out else model_key
    joined = re.sub(r"\bGPT (\d)", r"GPT-\1", joined)
    return joined


def estimate_cost_usd(
    model_key: str,
    input_tok: int,
    output_tok: int,
    cache_read_tok: int,
    cache_write_tok: int,
    pricing: dict[str, Any],
    provider: str,
) -> float:
    models = pricing.get("models", {})
    rates = models.get(model_key)
    if not rates:
        for k, v in models.items():
            if model_key.startswith(k):
                rates = v
                break
    if not rates:
        rates = pricing.get("provider_fallbacks", {}).get(
            provider, {"input": 1.0, "output": 4.0, "cache_read": 0.1, "cache_write": 0.0}
        )
    return (
        (input_tok * float(rates.get("input", 1.0)))
        + (output_tok * float(rates.get("output", 4.0)))
        + (cache_read_tok * float(rates.get("cache_read", 0.1)))
        + (cache_write_tok * float(rates.get("cache_write", 0.0)))
    ) / 1_000_000.0


def open_sqlite_ro(path: Path) -> sqlite3.Connection | None:
    if not path.exists():
        return None
    for uri in (f"file:{path}?mode=ro", f"file:{path}?mode=ro&immutable=1"):
        try:
            con = sqlite3.connect(uri, uri=True, timeout=2.0)
            con.execute("SELECT 1")
            return con
        except Exception:
            continue
    return None


def get_machine_name() -> str:
    if sys.platform == "darwin":
        try:
            out = subprocess.check_output(
                ["sysctl", "-n", "hw.model"], text=True, stderr=subprocess.DEVNULL, timeout=2
            ).strip()
            if "Macmini" in out or "Mac14,3" in out or "Mac14,12" in out or "Mac16,10" in out or "Mac16,11" in out:
                return "Mac mini"
            if "MacBookPro" in out or "Mac15," in out or "Mac16,1" in out or "Mac16,6" in out:
                return "MacBook Pro"
            if "MacBookAir" in out or "Mac14,2" in out or "Mac15,12" in out:
                return "MacBook Air"
            if "MacStudio" in out or "Mac14,13" in out or "Mac14,14" in out:
                return "Mac Studio"
            if "iMac" in out:
                return "iMac"
            if out:
                return out
        except Exception:
            pass
        return "Mac"
    if sys.platform == "win32":
        return "Windows PC"
    if sys.platform.startswith("linux"):
        dmi = Path("/sys/devices/virtual/dmi/id/product_name")
        if dmi.exists():
            try:
                val = dmi.read_text(encoding="utf-8", errors="ignore").strip()
                if val and val.lower() not in ("system product name", "to be filled by o.e.m.", "default string"):
                    return val[:32]
            except Exception:
                pass
        return "Linux"
    return platform.system() or "Desktop"


def _xdg_data_home() -> Path:
    val = os.environ.get("XDG_DATA_HOME", "").strip()
    return Path(val) if val else Path.home() / ".local" / "share"


def _win_local_appdata() -> Path | None:
    val = os.environ.get("LOCALAPPDATA", "").strip()
    return Path(val) if val else None


def _win_roaming_appdata() -> Path | None:
    val = os.environ.get("APPDATA", "").strip()
    return Path(val) if val else None


def scan_installed_apps() -> list[dict[str, Any]]:
    home = Path.home()
    apps: list[dict[str, Any]] = []
    seen_names: set[str] = set()

    if sys.platform == "darwin":
        roots = [Path("/Applications"), home / "Applications"]
        for root in roots:
            if not root.exists():
                continue
            for depth_pattern in ("*.app", "*/*.app"):
                for app_path in sorted(root.glob(depth_pattern)):
                    if not app_path.is_dir():
                        continue
                    plist_path = app_path / "Contents" / "Info.plist"
                    bundle_id = ""
                    display_name = app_path.stem
                    is_menubar = False
                    category = ""
                    if plist_path.exists():
                        try:
                            with plist_path.open("rb") as fh:
                                pl = plistlib.load(fh)
                            bundle_id = str(pl.get("CFBundleIdentifier") or "")
                            display_name = str(
                                pl.get("CFBundleDisplayName")
                                or pl.get("CFBundleName")
                                or app_path.stem
                            ).strip()
                            is_menubar = bool(pl.get("LSUIElement") or pl.get("LSBackgroundOnly"))
                            category = str(pl.get("LSApplicationCategoryType") or "")
                        except Exception:
                            pass
                    key = display_name.lower()
                    if key in seen_names:
                        continue
                    seen_names.add(key)

                    try:
                        st = app_path.stat()
                        birth = getattr(st, "st_birthtime", None) or st.st_mtime
                        installed_date = dt.datetime.fromtimestamp(birth).date().isoformat()
                    except Exception:
                        installed_date = ""

                    is_game = is_known_game(display_name, bundle_id, category)
                    apps.append(
                        {
                            "name": display_name,
                            "path": str(app_path),
                            "bundle_id": bundle_id,
                            "installed_date": installed_date,
                            "is_menubar": is_menubar,
                            "is_game": is_game,
                            "category": category,
                        }
                    )
        return apps

    if sys.platform.startswith("linux"):
        roots = [Path("/usr/share/applications"), _xdg_data_home() / "applications"]
        for root in roots:
            if not root.exists():
                continue
            for desk in sorted(root.glob("*.desktop")):
                try:
                    text = desk.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    continue
                name = ""
                cats = ""
                nodisplay = False
                for line in text.splitlines():
                    if line.startswith("Name=") and not name:
                        name = line.split("=", 1)[1].strip()
                    elif line.startswith("Categories="):
                        cats = line.split("=", 1)[1].strip()
                    elif line.strip() == "NoDisplay=true":
                        nodisplay = True
                if not name or nodisplay or name.lower() in seen_names:
                    continue
                seen_names.add(name.lower())
                try:
                    installed_date = dt.datetime.fromtimestamp(desk.stat().st_mtime).date().isoformat()
                except Exception:
                    installed_date = ""
                apps.append(
                    {
                        "name": name,
                        "path": str(desk),
                        "bundle_id": desk.stem,
                        "installed_date": installed_date,
                        "is_menubar": "tray" in cats.lower() or "applet" in cats.lower(),
                        "is_game": is_known_game(name, desk.stem, cats),
                        "category": cats,
                    }
                )
        return apps

    if sys.platform == "win32":
        roots = []
        prog_data = os.environ.get("PROGRAMDATA", "").strip()
        if prog_data:
            roots.append(Path(prog_data) / "Microsoft/Windows/Start Menu/Programs")
        roam = _win_roaming_appdata()
        if roam:
            roots.append(roam / "Microsoft/Windows/Start Menu/Programs")
        for root in roots:
            if not root.exists():
                continue
            for lnk in sorted(root.rglob("*.lnk")):
                name = lnk.stem.strip()
                if not name or "uninstall" in name.lower() or name.lower() in seen_names:
                    continue
                seen_names.add(name.lower())
                try:
                    installed_date = dt.datetime.fromtimestamp(lnk.stat().st_mtime).date().isoformat()
                except Exception:
                    installed_date = ""
                apps.append(
                    {
                        "name": name,
                        "path": str(lnk),
                        "bundle_id": "",
                        "installed_date": installed_date,
                        "is_menubar": False,
                        "is_game": is_known_game(name),
                        "category": "",
                    }
                )
        return apps

    return apps


def normalize_app_name_from_path(raw_path: str, fallback_name: str = "") -> str:
    if raw_path:
        norm = raw_path.replace("\\", "/")
        m = re.search(r"/([^/]+)\.app(?:/|$)", norm)
        if m:
            return m.group(1)
        if fallback_name:
            return re.sub(r"\.exe$", "", fallback_name.strip(), flags=re.IGNORECASE)
        base = norm.rstrip("/").rsplit("/", 1)[-1]
        if base:
            return re.sub(r"\.exe$", "", base, flags=re.IGNORECASE)
    if fallback_name:
        return re.sub(r"\.exe$", "", fallback_name.strip(), flags=re.IGNORECASE)
    return ""


def scan_macos_spotlight(
    start: dt.date | None,
    end: dt.date | None,
    installed_apps: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Built-in macOS Spotlight metadata fallback (zero permissions, no third-party tracker)."""
    if sys.platform != "darwin":
        return None, {"source": "macOS Spotlight", "status": "unsupported_os", "path": "/Applications"}

    # Include user /Applications plus key built-in /System/Applications (Safari, Notes, etc.)
    candidates: dict[str, dict[str, Any]] = {}
    for a in installed_apps:
        if a.get("is_menubar"):
            continue
        p = a.get("path", "")
        if p and Path(p).exists():
            candidates[p] = a

    sys_apps_root = Path("/System/Applications")
    if sys_apps_root.exists():
        for app_path in sorted(sys_apps_root.glob("*.app")):
            if not app_path.is_dir():
                continue
            p_str = str(app_path)
            if p_str not in candidates:
                candidates[p_str] = {
                    "name": app_path.stem,
                    "path": p_str,
                    "bundle_id": "",
                    "is_menubar": False,
                    "is_game": is_known_game(app_path.stem),
                }

    paths = list(candidates.keys())
    if not paths:
        return None, {"source": "macOS Spotlight", "status": "not_found", "path": "/Applications"}

    apps_list: list[dict[str, Any]] = []
    all_days: set[str] = set()
    batch_size = 100

    try:
        for i in range(0, len(paths), batch_size):
            batch = paths[i : i + batch_size]
            out = subprocess.check_output(
                [
                    "mdls",
                    "-plist",
                    "-",
                    "-name",
                    "kMDItemDisplayName",
                    "-name",
                    "kMDItemUseCount",
                    "-name",
                    "kMDItemUsedDates",
                    "-name",
                    "kMDItemLastUsedDate",
                    *batch,
                ],
                stderr=subprocess.DEVNULL,
                timeout=15,
            )
            records = plistlib.loads(out)
            if not isinstance(records, list):
                continue
            for p_str, rec in zip(batch, records):
                if not isinstance(rec, dict):
                    continue
                meta = candidates.get(p_str, {})
                name = str(meta.get("name") or rec.get("kMDItemDisplayName") or Path(p_str).stem).strip()
                if name.endswith(".app"):
                    name = name[:-4]
                low = name.lower()
                if low in OS_HELPER_APPS or low.startswith("com.apple.") or "helper" in low:
                    continue

                raw_dates = rec.get("kMDItemUsedDates") or []
                app_days: set[str] = set()
                for item in raw_dates:
                    if isinstance(item, dt.datetime):
                        d = item.date()
                    else:
                        d = parse_iso_date(str(item))
                    if d and in_range(d, start, end):
                        app_days.add(d.isoformat())
                        all_days.add(d.isoformat())

                launches = int(rec.get("kMDItemUseCount") or 0)
                if not app_days:
                    continue

                is_game = bool(meta.get("is_game")) or is_known_game(name)
                apps_list.append(
                    {
                        "name": name,
                        "value": len(app_days),
                        "days": len(app_days),
                        "launches": launches,
                        "is_game": is_game,
                        "app_path": p_str,
                    }
                )
    except Exception as exc:
        return None, {"source": "macOS Spotlight", "status": f"error: {exc}", "path": "/Applications"}

    if not apps_list:
        return None, {"source": "macOS Spotlight", "status": "empty", "path": "/Applications"}

    apps_list.sort(key=lambda x: (x["days"], x["launches"]), reverse=True)
    date_min = min(all_days) if all_days else ""
    date_max = max(all_days) if all_days else ""
    return (
        {
            "source": "macOS Spotlight",
            "unit": "days",
            "date_min": date_min,
            "date_max": date_max,
            "active_days": len(all_days),
            "total_apps": len(apps_list),
            "metric_note": "Active days used from built-in macOS Spotlight metadata (grant Full Disk Access for exact Screen Time hours).",
            "apps": apps_list,
        },
        {
            "source": "macOS Spotlight",
            "status": "ok",
            "path": "/Applications (mdls)",
            "summary": f"{len(apps_list)} apps across {len(all_days)} active days ({date_min} to {date_max})",
        },
    )


def _parse_windows_userassist_entries(
    entries: list[tuple[str, bytes]],
    installed_by_name: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Decode Windows UserAssist ROT13 registry entries into app focus hours."""
    import codecs
    import struct

    msec_by_app: dict[str, float] = defaultdict(float)
    runs_by_app: dict[str, int] = defaultdict(int)

    for raw_name, blob in entries:
        if not isinstance(blob, (bytes, bytearray)) or len(blob) < 16:
            continue
        decoded = codecs.decode(raw_name, "rot_13").strip()
        if not decoded or decoded.upper().startswith("UEME_"):
            continue
        run_count = struct.unpack_from("<I", blob, 4)[0]
        focus_ms = struct.unpack_from("<I", blob, 12)[0]
        if focus_ms <= 0:
            continue
        # Strip Windows KNOWNFOLDERID GUID prefix like {1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\...
        cleaned = re.sub(r"^\{[0-9A-Fa-f-]+\}[\\/]", "", decoded)
        cleaned = re.sub(r"\.lnk$", "", cleaned, flags=re.IGNORECASE)
        app_name = normalize_app_name_from_path(cleaned)
        if not app_name or "uninstall" in app_name.lower() or "setup" in app_name.lower():
            continue
        low = app_name.lower()
        if low in OS_HELPER_APPS:
            continue
        msec_by_app[app_name] += float(focus_ms)
        runs_by_app[app_name] += int(run_count)

    apps_list = []
    for name, msec in sorted(msec_by_app.items(), key=lambda x: x[1], reverse=True):
        hrs = round(msec / 3_600_000.0, 2)
        if hrs <= 0:
            continue
        inst = installed_by_name.get(name.lower(), {})
        is_game = bool(inst.get("is_game")) or is_known_game(name)
        apps_list.append(
            {
                "name": inst.get("name") or name,
                "hours": hrs,
                "value": hrs,
                "launches": runs_by_app.get(name, 0),
                "is_game": is_game,
                "app_path": inst.get("path", ""),
            }
        )
    return apps_list


def scan_windows_userassist(
    installed_by_name: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Built-in Windows Explorer UserAssist focus time (zero installs, no admin required)."""
    reg_path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\UserAssist\{CEBFF5CD-ACE2-4F4F-9178-9926F41749EA}\Count"
    if sys.platform != "win32":
        return None, {"source": "Windows UserAssist", "status": "unsupported_os", "path": f"HKCU\\{reg_path}"}

    try:
        import winreg  # type: ignore[import-not-found]
    except Exception:
        return None, {"source": "Windows UserAssist", "status": "unavailable", "path": f"HKCU\\{reg_path}"}

    entries: list[tuple[str, bytes]] = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path) as key:
            idx = 0
            while True:
                try:
                    val_name, val_data, _ = winreg.EnumValue(key, idx)
                    if isinstance(val_data, bytes):
                        entries.append((str(val_name), val_data))
                    idx += 1
                except OSError:
                    break
    except Exception as exc:
        return None, {"source": "Windows UserAssist", "status": f"error: {exc}", "path": f"HKCU\\{reg_path}"}

    apps_list = _parse_windows_userassist_entries(entries, installed_by_name)
    if not apps_list:
        return None, {"source": "Windows UserAssist", "status": "empty", "path": f"HKCU\\{reg_path}"}

    return (
        {
            "source": "Windows UserAssist",
            "unit": "hours",
            "date_min": "",
            "date_max": "",
            "is_cumulative": True,
            "active_days": 0,
            "total_apps": len(apps_list),
            "metric_note": "Cumulative foreground focus hours from built-in Windows UserAssist.",
            "apps": apps_list,
        },
        {
            "source": "Windows UserAssist",
            "status": "ok",
            "path": f"HKCU\\{reg_path}",
            "summary": f"{len(apps_list)} apps (cumulative focus hours)",
        },
    )


def scan_linux_recent_activity(
    start: dt.date | None,
    end: dt.date | None,
    installed_by_name: dict[str, dict[str, Any]],
    override_path: Path | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Built-in Linux Freedesktop recently-used.xbel fallback (zero installs)."""
    xbel_path = override_path or (_xdg_data_home() / "recently-used.xbel")
    if not xbel_path.exists():
        return None, {"source": "Linux Recent Activity", "status": "not_found", "path": str(xbel_path)}

    import xml.etree.ElementTree as ET

    days_by_app: dict[str, set[str]] = defaultdict(set)
    touches_by_app: dict[str, int] = defaultdict(int)
    all_days: set[str] = set()

    try:
        tree = ET.parse(xbel_path)
        root = tree.getroot()
        for bm in root.iter():
            if not bm.tag.endswith("bookmark"):
                continue
            bm_day = parse_iso_date(bm.attrib.get("modified") or bm.attrib.get("visited") or bm.attrib.get("added"))
            if not in_range(bm_day, start, end):
                continue
            for elem in bm.iter():
                if not elem.tag.endswith("application"):
                    continue
                app_name = str(elem.attrib.get("name") or "").strip()
                if not app_name:
                    continue
                app_day = parse_iso_date(elem.attrib.get("modified")) or bm_day
                if not in_range(app_day, start, end):
                    continue
                cnt = int(elem.attrib.get("count") or 1)
                if app_day:
                    days_by_app[app_name].add(app_day.isoformat())
                    all_days.add(app_day.isoformat())
                touches_by_app[app_name] += max(cnt, 1)
    except Exception as exc:
        return None, {"source": "Linux Recent Activity", "status": f"error: {exc}", "path": str(xbel_path)}

    apps_list = []
    for name, dset in sorted(days_by_app.items(), key=lambda kv: (len(kv[1]), touches_by_app[kv[0]]), reverse=True):
        low = name.lower()
        if low in OS_HELPER_APPS:
            continue
        inst = installed_by_name.get(low, {})
        is_game = bool(inst.get("is_game")) or is_known_game(name)
        apps_list.append(
            {
                "name": inst.get("name") or name,
                "value": len(dset),
                "days": len(dset),
                "touches": touches_by_app[name],
                "is_game": is_game,
                "app_path": inst.get("path", ""),
            }
        )

    if not apps_list:
        return None, {"source": "Linux Recent Activity", "status": "empty", "path": str(xbel_path)}

    date_min = min(all_days) if all_days else ""
    date_max = max(all_days) if all_days else ""
    return (
        {
            "source": "Linux Recent Activity",
            "unit": "days",
            "date_min": date_min,
            "date_max": date_max,
            "active_days": len(all_days),
            "total_apps": len(apps_list),
            "metric_note": "Active days from built-in Freedesktop recently-used.xbel (install ActivityWatch for exact hours).",
            "apps": apps_list,
        },
        {
            "source": "Linux Recent Activity",
            "status": "ok",
            "path": str(xbel_path),
            "summary": f"{len(apps_list)} apps across {len(all_days)} active days ({date_min} to {date_max})",
        },
    )


def scan_activitywatch(
    start: dt.date | None,
    end: dt.date | None,
    installed_by_name: dict[str, dict[str, Any]],
    override_db: Path | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Cross-platform ActivityWatch SQLite scanner (macOS, Linux, Windows)."""
    home = Path.home()
    candidates: list[Path] = []
    if override_db:
        candidates.append(override_db)
    candidates.extend(
        [
            home / "Library/Application Support/activitywatch/aw-server/peewee-sqlite.v2.db",
            _xdg_data_home() / "activitywatch/aw-server/peewee-sqlite.v2.db",
        ]
    )
    for win_root in (_win_local_appdata(), _win_roaming_appdata()):
        if win_root:
            candidates.append(win_root / "activitywatch/activitywatch/aw-server/peewee-sqlite.v2.db")
            candidates.append(win_root / "activitywatch/aw-server/peewee-sqlite.v2.db")

    db_path = next((p for p in candidates if p.exists()), None)
    if not db_path:
        return None, {"source": "ActivityWatch", "status": "not_found", "path": str(candidates[0])}

    con = open_sqlite_ro(db_path)
    if not con:
        return None, {"source": "ActivityWatch", "status": "unreadable", "path": str(db_path)}

    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "bucketmodel" not in tables or "eventmodel" not in tables:
            return None, {"source": "ActivityWatch", "status": "unsupported_schema", "path": str(db_path)}

        bucket_keys = [
            r[0]
            for r in con.execute(
                "SELECT key FROM bucketmodel WHERE id LIKE 'aw-watcher-window%' OR type = 'currentwindow'"
            )
        ]
        if not bucket_keys:
            return None, {"source": "ActivityWatch", "status": "empty", "path": str(db_path)}

        sec_by_app: dict[str, float] = defaultdict(float)
        days_seen: set[str] = set()
        placeholders = ",".join("?" for _ in bucket_keys)
        rows = con.execute(
            f"SELECT timestamp, duration, datastr FROM eventmodel WHERE bucket_id IN ({placeholders}) AND duration > 0",
            bucket_keys,
        )
        for ts, dur, datastr in rows:
            day = parse_iso_date(ts)
            if not in_range(day, start, end):
                continue
            d_sec = float(dur or 0)
            if d_sec <= 0 or d_sec > 86400:
                continue
            try:
                payload = json.loads(datastr)
            except Exception:
                continue
            raw_app = str(payload.get("app") or "").strip()
            if not raw_app:
                continue
            app_name = normalize_app_name_from_path(raw_app, raw_app)
            if day:
                days_seen.add(day.isoformat())
            sec_by_app[app_name] += d_sec

        apps_list = []
        for name, sec in sorted(sec_by_app.items(), key=lambda x: x[1], reverse=True):
            low = name.lower()
            if low in OS_HELPER_APPS or low.startswith("com.apple."):
                continue
            inst = installed_by_name.get(low, {})
            is_game = bool(inst.get("is_game")) or is_known_game(name)
            hrs = round(sec / 3600.0, 2)
            apps_list.append(
                {
                    "name": inst.get("name") or name,
                    "hours": hrs,
                    "value": hrs,
                    "is_game": is_game,
                    "app_path": inst.get("path", ""),
                }
            )
        date_min = min(days_seen) if days_seen else ""
        date_max = max(days_seen) if days_seen else ""
        return (
            {
                "source": "ActivityWatch",
                "unit": "hours",
                "date_min": date_min,
                "date_max": date_max,
                "active_days": len(days_seen),
                "total_apps": len(apps_list),
                "apps": apps_list,
            },
            {
                "source": "ActivityWatch",
                "status": "ok",
                "path": str(db_path),
                "summary": f"{len(apps_list)} apps across {len(days_seen)} days ({date_min} to {date_max})",
            },
        )
    except Exception as exc:
        return None, {"source": "ActivityWatch", "status": f"error: {exc}", "path": str(db_path)}
    finally:
        con.close()


def scan_knowledgec(
    start: dt.date | None, end: dt.date | None, installed_by_bundle: dict[str, dict[str, Any]]
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    db_path = Path.home() / "Library/Application Support/Knowledge/knowledgeC.db"
    if not db_path.exists():
        return None, {"source": "macOS Screen Time", "status": "not_found", "path": str(db_path)}
    if not os.access(db_path, os.R_OK):
        return None, {
            "source": "macOS Screen Time",
            "status": "needs_full_disk_access",
            "path": str(db_path),
        }
    con = open_sqlite_ro(db_path)
    if not con:
        return None, {
            "source": "macOS Screen Time",
            "status": "needs_full_disk_access",
            "path": str(db_path),
        }

    apple_epoch = dt.datetime(2001, 1, 1, tzinfo=dt.timezone.utc)
    sec_by_app: dict[str, float] = defaultdict(float)
    days_seen: set[str] = set()
    try:
        rows = con.execute(
            """
            SELECT ZVALUESTRING, ZSTARTDATE, ZENDDATE
            FROM ZOBJECT
            WHERE ZSTREAMNAME = '/app/usage'
              AND ZVALUESTRING IS NOT NULL
              AND ZENDDATE > ZSTARTDATE
            """
        )
        for bundle_id, zstart, zend in rows:
            try:
                day = (apple_epoch + dt.timedelta(seconds=float(zstart))).date()
            except Exception:
                continue
            if not in_range(day, start, end):
                continue
            dur = float(zend) - float(zstart)
            if dur <= 0 or dur > 86400:
                continue
            days_seen.add(day.isoformat())
            b = str(bundle_id)
            inst = installed_by_bundle.get(b.lower())
            name = inst["name"] if inst else b.split(".")[-1]
            sec_by_app[name] += dur

        apps_list = []
        for name, sec in sorted(sec_by_app.items(), key=lambda x: x[1], reverse=True):
            low = name.lower()
            if low in OS_HELPER_APPS:
                continue
            is_game = is_known_game(name)
            hrs = round(sec / 3600.0, 2)
            apps_list.append(
                {
                    "name": name,
                    "hours": hrs,
                    "value": hrs,
                    "is_game": is_game,
                }
            )
        date_min = min(days_seen) if days_seen else ""
        date_max = max(days_seen) if days_seen else ""
        return (
            {
                "source": "macOS Screen Time",
                "unit": "hours",
                "date_min": date_min,
                "date_max": date_max,
                "active_days": len(days_seen),
                "total_apps": len(apps_list),
                "apps": apps_list,
            },
            {
                "source": "macOS Screen Time",
                "status": "ok",
                "path": str(db_path),
                "summary": f"{len(apps_list)} apps across {len(days_seen)} days ({date_min} to {date_max})",
            },
        )
    except Exception as exc:
        return None, {"source": "macOS Screen Time", "status": f"error: {exc}", "path": str(db_path)}
    finally:
        con.close()


def scan_claude_dir(
    root: Path, start: dt.date | None, end: dt.date | None, pricing: dict[str, Any]
) -> tuple[dict[str, dict[str, Any]], set[str], int]:
    """Scan a ~/.claude* directory using streaming message-id deduplication."""
    projects_dir = root / "projects"
    if not projects_dir.exists():
        return {}, set(), 0

    # Deduplicate by (session_id, message_id) so streaming updates count once (final values)
    per_msg: dict[tuple[str, str], dict[str, Any]] = {}
    days_seen: set[str] = set()
    files = list(projects_dir.rglob("*.jsonl"))

    for fpath in files:
        try:
            with fpath.open("r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    if '"usage"' not in line:
                        continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    msg = obj.get("message")
                    if not isinstance(msg, dict):
                        continue
                    usage = msg.get("usage")
                    if not isinstance(usage, dict):
                        continue
                    day = parse_iso_date(obj.get("timestamp"))
                    if not in_range(day, start, end):
                        continue
                    model_raw = str(msg.get("model") or obj.get("requestedModel") or "")
                    model_key = canonical_model_key(model_raw)
                    if not model_key:
                        continue
                    sid = str(obj.get("sessionId") or fpath.stem)
                    mid = str(msg.get("id") or obj.get("requestId") or obj.get("uuid") or "")
                    inp = int(usage.get("input_tokens") or 0)
                    out = int(usage.get("output_tokens") or 0)
                    cr = int(usage.get("cache_read_input_tokens") or 0)
                    cw = int(usage.get("cache_creation_input_tokens") or 0)
                    if inp + out + cr + cw <= 0:
                        continue
                    if day:
                        days_seen.add(day.isoformat())
                    k = (sid, mid) if mid else (sid, f"{fpath.name}:{len(per_msg)}")
                    prev = per_msg.get(k)
                    if not prev or (out >= prev["output"] and (inp + cr + cw) >= (prev["input"] + prev["cache_read"] + prev["cache_write"])):
                        per_msg[k] = {
                            "model": model_key,
                            "input": inp,
                            "output": out,
                            "cache_read": cr,
                            "cache_write": cw,
                            "day": day.isoformat() if day else "",
                        }
        except Exception:
            continue

    agg: dict[str, dict[str, Any]] = {}
    for item in per_msg.values():
        mk = item["model"]
        prov = infer_provider(mk, "Anthropic")
        cost = estimate_cost_usd(mk, item["input"], item["output"], item["cache_read"], item["cache_write"], pricing, prov)
        bucket = agg.setdefault(
            mk,
            {"model_key": mk, "provider": prov, "tokens": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "usd": 0.0, "calls": 0},
        )
        bucket["input"] += item["input"]
        bucket["output"] += item["output"]
        bucket["cache_read"] += item["cache_read"]
        bucket["cache_write"] += item["cache_write"]
        bucket["tokens"] += item["input"] + item["output"] + item["cache_read"] + item["cache_write"]
        bucket["usd"] += cost
        bucket["calls"] += 1
    return agg, days_seen, len(files)


def scan_codex(
    start: dt.date | None, end: dt.date | None, pricing: dict[str, Any]
) -> tuple[dict[str, dict[str, Any]], set[str], dict[str, Any]]:
    root = Path.home() / ".codex" / "sessions"
    if not root.exists():
        return {}, set(), {"source": "Codex CLI", "status": "not_found", "path": str(root)}

    files = list(root.rglob("*.jsonl"))
    agg: dict[str, dict[str, Any]] = {}
    days_seen: set[str] = set()

    for fpath in files:
        current_model = "gpt-5.3-codex"
        prev_total_tuple: tuple[int, int, int, int] | None = None
        try:
            with fpath.open("r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    if "turn_context" not in line and "token_count" not in line and "session_meta" not in line:
                        continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    t = obj.get("type")
                    payload = obj.get("payload")
                    if not isinstance(payload, dict):
                        continue
                    if t == "turn_context" and payload.get("model"):
                        mk = canonical_model_key(str(payload["model"]))
                        if mk:
                            current_model = mk
                        continue
                    if t == "event_msg" and payload.get("type") == "token_count":
                        day = parse_iso_date(obj.get("timestamp"))
                        if not in_range(day, start, end):
                            continue
                        info = payload.get("info")
                        if not isinstance(info, dict):
                            continue
                        tot = info.get("total_token_usage")
                        last = info.get("last_token_usage")
                        # Prefer monotonic delta of total_token_usage to avoid duplicate snapshots
                        if isinstance(tot, dict):
                            cur_tuple = (
                                int(tot.get("input_tokens") or 0),
                                int(tot.get("cached_input_tokens") or 0),
                                int(tot.get("cache_write_input_tokens") or 0),
                                int(tot.get("output_tokens") or 0),
                            )
                            if prev_total_tuple == cur_tuple:
                                continue
                            if prev_total_tuple and all(cur_tuple[i] >= prev_total_tuple[i] for i in range(4)):
                                d_in = cur_tuple[0] - prev_total_tuple[0]
                                d_cr = cur_tuple[1] - prev_total_tuple[1]
                                d_cw = cur_tuple[2] - prev_total_tuple[2]
                                d_out = cur_tuple[3] - prev_total_tuple[3]
                            else:
                                d_in, d_cr, d_cw, d_out = cur_tuple
                            prev_total_tuple = cur_tuple
                        elif isinstance(last, dict):
                            d_in = int(last.get("input_tokens") or 0)
                            d_cr = int(last.get("cached_input_tokens") or 0)
                            d_cw = int(last.get("cache_write_input_tokens") or 0)
                            d_out = int(last.get("output_tokens") or 0)
                        else:
                            continue
                        # OpenAI reports input_tokens inclusive of cached_input_tokens
                        uncached_in = max(d_in - d_cr, 0)
                        total_tok = d_in + d_out + d_cw
                        if total_tok <= 0:
                            continue
                        if day:
                            days_seen.add(day.isoformat())
                        prov = infer_provider(current_model, "OpenAI")
                        cost = estimate_cost_usd(current_model, uncached_in, d_out, d_cr, d_cw, pricing, prov)
                        bucket = agg.setdefault(
                            current_model,
                            {"model_key": current_model, "provider": prov, "tokens": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "usd": 0.0, "calls": 0},
                        )
                        bucket["input"] += uncached_in
                        bucket["output"] += d_out
                        bucket["cache_read"] += d_cr
                        bucket["cache_write"] += d_cw
                        bucket["tokens"] += total_tok
                        bucket["usd"] += cost
                        bucket["calls"] += 1
        except Exception:
            continue

    tot_tok = sum(v["tokens"] for v in agg.values())
    return agg, days_seen, {
        "source": "Codex CLI",
        "status": "ok" if files else "empty",
        "path": str(root),
        "summary": f"{len(files)} session files, {tot_tok:,} tokens",
    }


def scan_grok(
    start: dt.date | None, end: dt.date | None, pricing: dict[str, Any]
) -> tuple[dict[str, dict[str, Any]], set[str], dict[str, Any]]:
    root = Path.home() / ".grok" / "sessions"
    if not root.exists():
        return {}, set(), {"source": "Grok Build", "status": "not_found", "path": str(root)}

    files = list(root.rglob("usage.json"))
    agg: dict[str, dict[str, Any]] = {}
    days_seen: set[str] = set()

    for fpath in files:
        try:
            with fpath.open("r", encoding="utf-8") as fh:
                doc = json.load(fh)
        except Exception:
            continue
        day = parse_iso_date(doc.get("updatedAt"))
        if not in_range(day, start, end):
            continue
        if day:
            days_seen.add(day.isoformat())
        sess = doc.get("session") or {}
        model_usage = sess.get("modelUsage") or {}
        if not model_usage and sess.get("primaryModelId"):
            model_usage = {sess["primaryModelId"]: sess}
        for raw_m, mdata in model_usage.items():
            mk = canonical_model_key(str(raw_m))
            if not mk:
                continue
            inp = int(mdata.get("inputTokens") or 0)
            out = int(mdata.get("outputTokens") or 0)
            cr = int(mdata.get("cachedReadTokens") or 0)
            cw = int(mdata.get("cacheCreationTokens") or 0)
            tot = int(mdata.get("totalTokens") or (inp + out + cw))
            ticks = mdata.get("costUsdTicks")
            prov = infer_provider(mk, "xAI")
            if ticks is not None:
                cost = float(ticks) / 1e10
            else:
                cost = estimate_cost_usd(mk, max(inp - cr, 0), out, cr, cw, pricing, prov)
            bucket = agg.setdefault(
                mk,
                {"model_key": mk, "provider": prov, "tokens": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "usd": 0.0, "calls": 0},
            )
            bucket["input"] += max(inp - cr, 0)
            bucket["output"] += out
            bucket["cache_read"] += cr
            bucket["cache_write"] += cw
            bucket["tokens"] += tot
            bucket["usd"] += cost
            bucket["calls"] += int(mdata.get("modelCalls") or 1)

    tot_tok = sum(v["tokens"] for v in agg.values())
    tot_usd = sum(v["usd"] for v in agg.values())
    return agg, days_seen, {
        "source": "Grok Build",
        "status": "ok" if files else "empty",
        "path": str(root),
        "summary": f"{len(files)} sessions, {tot_tok:,} tokens (${tot_usd:,.2f} exact)",
    }


def scan_opencode(
    start: dt.date | None, end: dt.date | None, pricing: dict[str, Any]
) -> tuple[dict[str, dict[str, Any]], set[str], dict[str, Any]]:
    candidates = [
        _xdg_data_home() / "opencode/opencode.db",
        Path.home() / ".local/share/opencode/opencode.db",
    ]
    for win_root in (_win_local_appdata(), _win_roaming_appdata()):
        if win_root:
            candidates.append(win_root / "opencode/opencode.db")
    db_path = next((p for p in candidates if p.exists()), None)
    if not db_path:
        return {}, set(), {"source": "OpenCode", "status": "not_found", "path": str(candidates[0])}

    con = open_sqlite_ro(db_path)
    if not con:
        return {}, set(), {"source": "OpenCode", "status": "unreadable", "path": str(db_path)}

    agg: dict[str, dict[str, Any]] = {}
    days_seen: set[str] = set()
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        table = "session_message" if "session_message" in tables else ("message" if "message" in tables else "")
        if not table:
            return {}, set(), {"source": "OpenCode", "status": "unsupported_schema", "path": str(db_path)}

        rows = con.execute(f"SELECT time_created, data FROM {table} WHERE data LIKE '%tokens%'")
        for time_created, data_str in rows:
            day = parse_iso_date(time_created)
            if not in_range(day, start, end):
                continue
            try:
                d = json.loads(data_str)
            except Exception:
                continue
            toks = d.get("tokens")
            if not isinstance(toks, dict):
                continue
            model_obj = d.get("model")
            raw_m = ""
            if isinstance(model_obj, dict):
                raw_m = str(model_obj.get("id") or "")
            else:
                raw_m = str(d.get("modelID") or "")
            mk = canonical_model_key(raw_m)
            if not mk:
                continue
            inp = int(toks.get("input") or 0)
            out = int(toks.get("output") or 0) + int(toks.get("reasoning") or 0)
            cache = toks.get("cache") if isinstance(toks.get("cache"), dict) else {}
            cr = int(cache.get("read") or 0)
            cw = int(cache.get("write") or 0)
            tot = inp + out + cr + cw
            if tot <= 0:
                continue
            if day:
                days_seen.add(day.isoformat())
            prov = infer_provider(mk, "OpenCode")
            logged_cost = float(d.get("cost") or 0.0)
            cost = logged_cost if logged_cost > 0 else estimate_cost_usd(mk, inp, out, cr, cw, pricing, prov)
            bucket = agg.setdefault(
                mk,
                {"model_key": mk, "provider": prov, "tokens": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "usd": 0.0, "calls": 0},
            )
            bucket["input"] += inp
            bucket["output"] += out
            bucket["cache_read"] += cr
            bucket["cache_write"] += cw
            bucket["tokens"] += tot
            bucket["usd"] += cost
            bucket["calls"] += 1

        tot_tok = sum(v["tokens"] for v in agg.values())
        return agg, days_seen, {
            "source": "OpenCode",
            "status": "ok",
            "path": str(db_path),
            "summary": f"{len(agg)} models, {tot_tok:,} tokens",
        }
    except Exception as exc:
        return {}, set(), {"source": "OpenCode", "status": f"error: {exc}", "path": str(db_path)}
    finally:
        con.close()


def merge_model_dicts(target: dict[str, dict[str, Any]], incoming: dict[str, dict[str, Any]]) -> None:
    for mk, vals in incoming.items():
        if mk not in target:
            target[mk] = dict(vals)
        else:
            t = target[mk]
            for fld in ("tokens", "input", "output", "cache_read", "cache_write", "calls"):
                t[fld] += vals[fld]
            t["usd"] += vals["usd"]


def format_tokens(n: int) -> str:
    if n >= 1_000_000_000:
        return f"{n / 1e9:.2f}B"
    if n >= 1_000_000:
        return f"{n / 1e6:.1f}M"
    if n >= 1_000:
        return f"{n / 1e3:.1f}K"
    return str(n)


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan local app and AI usage logs for Tech Stack Wrapped (read-only, 100% local).")
    parser.add_argument("--period", default=str(dt.date.today().year), help="Year (e.g. 2026), Nd (e.g. 30d), all, or YYYY-MM-DD..YYYY-MM-DD")
    parser.add_argument("--extra-claude-dir", action="append", default=[], help="Extra Claude config dir (e.g. ~/.claude-work)")
    parser.add_argument("--out", default="wrapped-scan.json", help="Output JSON summary path")
    parser.add_argument("--quiet", action="store_true", help="Suppress human-readable console report")
    args = parser.parse_args()

    try:
        start, end, period_label = parse_period(args.period)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    pricing = load_pricing()
    home = Path.home()
    sources_report: list[dict[str, Any]] = []

    # 1. Installed Mac apps
    installed_apps = scan_installed_apps()
    installed_by_name = {a["name"].lower(): a for a in installed_apps}
    installed_by_bundle = {a["bundle_id"].lower(): a for a in installed_apps if a.get("bundle_id")}

    # 2. App usage (built-in OS sources first, plus optional ActivityWatch)
    app_data: dict[str, Any] | None = None
    if sys.platform == "darwin":
        kc_data, kc_meta = scan_knowledgec(start, end, installed_by_bundle)
        sources_report.append(kc_meta)
        app_data = kc_data
        if app_data is None:
            aw_data, aw_meta = scan_activitywatch(start, end, installed_by_name)
            sources_report.append(aw_meta)
            app_data = aw_data
        if app_data is None:
            sp_data, sp_meta = scan_macos_spotlight(start, end, installed_apps)
            sources_report.append(sp_meta)
            app_data = sp_data
    elif sys.platform == "win32":
        aw_data, aw_meta = scan_activitywatch(start, end, installed_by_name)
        sources_report.append(aw_meta)
        app_data = aw_data
        if app_data is None:
            ua_data, ua_meta = scan_windows_userassist(installed_by_name)
            sources_report.append(ua_meta)
            app_data = ua_data
    else:
        aw_data, aw_meta = scan_activitywatch(start, end, installed_by_name)
        sources_report.append(aw_meta)
        app_data = aw_data
        if app_data is None:
            lx_data, lx_meta = scan_linux_recent_activity(start, end, installed_by_name)
            sources_report.append(lx_meta)
            app_data = lx_data

    # 3. AI logs
    combined_models: dict[str, dict[str, Any]] = {}
    ai_days: set[str] = set()

    # Claude Code primary (~/.claude)
    claude_primary = home / ".claude"
    c_prim_models, c_prim_days, c_prim_files = scan_claude_dir(claude_primary, start, end, pricing)
    c_prim_tok = sum(v["tokens"] for v in c_prim_models.values())
    merge_model_dicts(combined_models, c_prim_models)
    ai_days.update(c_prim_days)
    sources_report.append(
        {"source": "Claude Code (~/.claude)", "status": "ok" if c_prim_files else "not_found", "path": str(claude_primary), "summary": f"{c_prim_files} session files, {format_tokens(c_prim_tok)} tokens"}
    )

    # Auto-detect additional ~/.claude-* profiles (like ~/.claude-work) plus explicit flags
    extra_claude_dirs: list[Path] = []
    for p in sorted(home.glob(".claude-*")):
        if p.is_dir() and (p / "projects").is_dir():
            extra_claude_dirs.append(p)
    for raw in args.extra_claude_dir:
        p = Path(os.path.expanduser(raw))
        if p.is_dir() and p not in extra_claude_dirs and p != claude_primary:
            extra_claude_dirs.append(p)

    for extra_dir in extra_claude_dirs:
        ex_models, ex_days, ex_files = scan_claude_dir(extra_dir, start, end, pricing)
        ex_tok = sum(v["tokens"] for v in ex_models.values())
        merge_model_dicts(combined_models, ex_models)
        ai_days.update(ex_days)
        sources_report.append(
            {"source": f"Claude Profile ({extra_dir.name})", "status": "ok", "path": str(extra_dir), "summary": f"{ex_files} session files, {format_tokens(ex_tok)} tokens"}
        )

    # Codex CLI
    cx_models, cx_days, cx_meta = scan_codex(start, end, pricing)
    merge_model_dicts(combined_models, cx_models)
    ai_days.update(cx_days)
    sources_report.append(cx_meta)

    # Grok Build
    g_models, g_days, g_meta = scan_grok(start, end, pricing)
    merge_model_dicts(combined_models, g_models)
    ai_days.update(g_days)
    sources_report.append(g_meta)

    # OpenCode
    oc_models, oc_days, oc_meta = scan_opencode(start, end, pricing)
    merge_model_dicts(combined_models, oc_models)
    ai_days.update(oc_days)
    sources_report.append(oc_meta)

    # Finalize models list & provider totals
    models_out = []
    provider_totals: dict[str, dict[str, Any]] = {}
    for mk, vals in sorted(combined_models.items(), key=lambda kv: kv[1]["tokens"], reverse=True):
        disp = pretty_model_name(mk, pricing)
        prov = vals["provider"]
        models_out.append(
            {
                "model_key": mk,
                "name": disp,
                "provider": prov,
                "tokens": vals["tokens"],
                "api_usd": round(vals["usd"], 2),
                "calls": vals["calls"],
            }
        )
        pt = provider_totals.setdefault(prov, {"provider": prov, "tokens": 0, "api_usd": 0.0, "models": 0})
        pt["tokens"] += vals["tokens"]
        pt["api_usd"] += vals["usd"]
        pt["models"] += 1

    providers_out = sorted(
        [{**v, "api_usd": round(v["api_usd"], 2)} for v in provider_totals.values()],
        key=lambda x: x["api_usd"],
        reverse=True,
    )

    # Candidate shelves for interview (recently installed apps & menubar utilities)
    menubar_candidates = [
        {"name": a["name"], "installed_date": a["installed_date"], "path": a["path"]}
        for a in installed_apps
        if a["is_menubar"] and not a["is_game"]
    ]
    recent_apps = sorted(
        [
            {"name": a["name"], "installed_date": a["installed_date"], "path": a["path"], "is_menubar": a["is_menubar"]}
            for a in installed_apps
            if not a["is_game"] and a["installed_date"]
        ],
        key=lambda x: x["installed_date"],
        reverse=True,
    )[:30]

    total_tokens = sum(m["tokens"] for m in models_out)
    total_api_usd = round(sum(m["api_usd"] for m in models_out), 2)
    ai_date_min = min(ai_days) if ai_days else ""
    ai_date_max = max(ai_days) if ai_days else ""

    scan_payload = {
        "scanned_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "machine": get_machine_name(),
        "period": args.period,
        "period_label": period_label,
        "sources": sources_report,
        "apps": app_data,
        "ai": {
            "date_min": ai_date_min,
            "date_max": ai_date_max,
            "active_days": len(ai_days),
            "total_tokens": total_tokens,
            "total_api_usd": total_api_usd,
            "total_models": len(models_out),
            "models": models_out,
            "providers": providers_out,
        },
        "candidates": {
            "menubar_utilities": menubar_candidates[:25],
            "recent_installs": recent_apps,
            "installed_count": len(installed_apps),
        },
        "common_plans": pricing.get("common_plans", {}),
    }

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(out_path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8") as fh:
        json.dump(scan_payload, fh, indent=2)
    tmp_path.replace(out_path)

    if not args.quiet:
        print(f"Tech Stack Wrapped Scan ({period_label}) — {scan_payload['machine']}")
        print("-" * 60)
        print("Sources checked (read-only metadata only):")
        for s in sources_report:
            extra = f" — {s['summary']}" if s.get("summary") else ""
            print(f"  [{s['status']:<20}] {s['source']}{extra}")
        print()
        if app_data and app_data["apps"]:
            non_game = [a for a in app_data["apps"] if not a["is_game"]]
            games = [a["name"] for a in app_data["apps"] if a["is_game"]][:6]
            unit = app_data.get("unit", "hours")
            span = (
                f"{app_data['date_min']} to {app_data['date_max']}"
                if app_data.get("date_min")
                else ("cumulative" if app_data.get("is_cumulative") else "detected")
            )
            print(f"App usage ({app_data['source']}, {span}):")
            if unit == "hours":
                hrs = sum(float(a.get("hours") or a.get("value") or 0) for a in non_game)
                print(f"  {hrs:.1f}h non-game across {len(non_game)} apps")
                for i, a in enumerate(non_game[:10], 1):
                    val = float(a.get("hours") or a.get("value") or 0)
                    print(f"   {i:>2}. {a['name']:<24} {val:>6.1f}h")
            else:
                act_d = app_data.get("active_days") or 0
                print(f"  {act_d} active days across {len(non_game)} non-game apps")
                for i, a in enumerate(non_game[:10], 1):
                    val = int(a.get("days") or a.get("value") or 0)
                    print(f"   {i:>2}. {a['name']:<24} {val:>4}d")
            if app_data.get("metric_note"):
                print(f"  Note: {app_data['metric_note']}")
            if games:
                print(f"  Pre-flagged games: {', '.join(games)}")
        else:
            print("App usage: none readable (Apps slide will auto-skip cleanly)")
        print()
        print(f"AI models ({ai_date_min or 'n/a'} to {ai_date_max or 'n/a'}):")
        print(f"  {format_tokens(total_tokens)} tokens across {len(models_out)} models (~${total_api_usd:,.0f} API list value)")
        for i, m in enumerate(models_out[:10], 1):
            print(f"   {i:>2}. {m['name']:<24} {format_tokens(m['tokens']):>8}  (${m['api_usd']:,.0f})")
        print()
        print(f"Saved full scan to: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
