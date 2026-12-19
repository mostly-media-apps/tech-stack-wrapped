#!/usr/bin/env python3
"""
Editorial 1080p MP4, GIF, and PNG summary card renderer for Tech Stack Wrapped.

Streams raw RGB frames directly into ffmpeg (no huge temp frame folders on disk).
Gracefully falls back to PNG-only output when ffmpeg is unavailable.
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from icons import IconResolver  # noqa: E402

W, H = 1920, 1080
FPS = 30

THEMES: dict[str, dict[str, Any]] = {
    "dark": {
        "bg": (18, 17, 15),
        "surface": (28, 26, 24),
        "track": (38, 36, 33),
        "bar_muted": (108, 101, 93),
        "hairline": (36, 34, 31),
        "grid": (27, 25, 23),
        "text_primary": (239, 233, 222),
        "text_secondary": (170, 163, 152),
        "text_muted": (138, 132, 122),
        "accent": (234, 126, 71),
        "positive": (76, 195, 138),
        "providers": {
            "Anthropic": (234, 126, 71),
            "Claude": (234, 126, 71),
            "OpenAI": (239, 233, 222),
            "ChatGPT": (239, 233, 222),
            "Google": (90, 148, 245),
            "Gemini": (90, 148, 245),
            "xAI": (214, 176, 98),
            "Grok": (214, 176, 98),
            "OpenCode": (78, 188, 206),
            "OpenCode Go": (78, 188, 206),
            "DeepSeek": (118, 162, 238),
            "Moonshot": (176, 152, 214),
            "Cursor": (160, 168, 178),
        },
        "default_provider": (156, 150, 140),
    },
    "light": {
        "bg": (247, 244, 238),
        "surface": (253, 251, 247),
        "track": (232, 226, 215),
        "bar_muted": (146, 138, 126),
        "hairline": (222, 216, 205),
        "grid": (236, 231, 222),
        "text_primary": (31, 27, 22),
        "text_secondary": (94, 85, 74),
        "text_muted": (123, 114, 102),
        "accent": (200, 90, 36),
        "positive": (22, 163, 74),
        "providers": {
            "Anthropic": (200, 90, 36),
            "Claude": (200, 90, 36),
            "OpenAI": (31, 27, 22),
            "ChatGPT": (31, 27, 22),
            "Google": (37, 99, 235),
            "Gemini": (37, 99, 235),
            "xAI": (168, 120, 24),
            "Grok": (168, 120, 24),
            "OpenCode": (14, 116, 144),
            "OpenCode Go": (14, 116, 144),
            "DeepSeek": (59, 108, 212),
            "Moonshot": (124, 88, 178),
            "Cursor": (82, 88, 98),
        },
        "default_provider": (123, 114, 102),
    },
}


class Fonts:
    def __init__(self) -> None:
        self.serif_path = self._pick(
            [
                "/System/Library/Fonts/NewYork.ttf",
                "/System/Library/Fonts/Supplemental/Georgia.ttf",
                "C:/Windows/Fonts/georgia.ttf",
                "C:/Windows/Fonts/times.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
                "/usr/share/fonts/TTF/DejaVuSerif.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
            ]
        )
        self.sans_path = self._pick(
            [
                "/System/Library/Fonts/SFNS.ttf",
                "/System/Library/Fonts/HelveticaNeue.ttc",
                "C:/Windows/Fonts/segoeui.ttf",
                "C:/Windows/Fonts/arial.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "/usr/share/fonts/TTF/DejaVuSans.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            ]
        )
        self.mono_path = self._pick(
            [
                "/System/Library/Fonts/SFNSMono.ttf",
                "/System/Library/Fonts/Menlo.ttc",
                "C:/Windows/Fonts/consola.ttf",
                "C:/Windows/Fonts/cour.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
                "/usr/share/fonts/TTF/DejaVuSansMono.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
            ]
        )
        self._cache: dict[tuple[str, int, str], ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}

    @staticmethod
    def _pick(paths: list[str]) -> str | None:
        for p in paths:
            if Path(p).exists():
                return p
        return None

    def get(self, family: str, size: int, variation: str = "") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        key = (family, size, variation)
        if key in self._cache:
            return self._cache[key]
        path = {"serif": self.serif_path, "sans": self.sans_path, "mono": self.mono_path}.get(family)
        font: ImageFont.FreeTypeFont | ImageFont.ImageFont
        if path:
            try:
                font = ImageFont.truetype(path, size)
                if variation and hasattr(font, "set_variation_by_name"):
                    try:
                        font.set_variation_by_name(variation)
                    except Exception:
                        pass
            except Exception:
                font = ImageFont.load_default()
        else:
            font = ImageFont.load_default()
        self._cache[key] = font
        return font


def ease_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def fmt_tokens(n: float | int) -> str:
    v = float(n)
    if v >= 1e9:
        return f"{v / 1e9:.2f}B"
    if v >= 1e6:
        return f"{v / 1e6:.1f}M"
    if v >= 1e3:
        return f"{v / 1e3:.0f}K"
    return f"{int(round(v))}"


def fmt_usd(v: float | int, estimated: bool = False) -> str:
    prefix = "~$" if estimated else "$"
    val = float(v)
    if val >= 1000:
        return f"{prefix}{val:,.0f}"
    if val >= 10 or val == int(val):
        return f"{prefix}{val:,.0f}"
    return f"{prefix}{val:,.2f}"


def fmt_hours(v: float) -> str:
    return f"{v:.1f}h"


def app_metric_value(item: dict[str, Any]) -> float:
    for key in ("hours", "days", "launches", "value"):
        if item.get(key) is not None:
            return float(item[key])
    return 0.0


def fmt_app_metric(v: float, unit: str = "hours") -> str:
    u = (unit or "hours").lower()
    if u == "days":
        return f"{int(round(v))}d"
    if u == "launches":
        return f"{int(round(v)):,}x"
    return f"{v:.1f}h"


def fmt_app_tick(v: float, unit: str = "hours") -> str:
    u = (unit or "hours").lower()
    if u == "days":
        return f"{int(round(v))}d"
    if u == "launches":
        return f"{int(round(v))}x"
    return f"{int(round(v))}h"


def apps_headline_metric(apps_cfg: dict[str, Any]) -> tuple[str, str]:
    unit = str(apps_cfg.get("unit") or "hours").lower()
    items = apps_cfg.get("items") or []
    if unit == "days":
        tot = int(round(float(apps_cfg.get("total_days") or apps_cfg.get("active_days") or max((app_metric_value(a) for a in items), default=0))))
        return f"{tot}d", "active days"
    if unit == "launches":
        tot = int(round(float(apps_cfg.get("total_launches") or sum(app_metric_value(a) for a in items))))
        return f"{tot:,}", "app launches"
    hrs = float(apps_cfg.get("total_hours") or sum(app_metric_value(a) for a in items))
    return fmt_hours(hrs), apps_cfg.get("subtitle", "active time").lower()


def provider_color(theme: dict[str, Any], name: str) -> tuple[int, int, int]:
    provs = theme["providers"]
    if name in provs:
        return provs[name]
    low = name.lower()
    for k, col in provs.items():
        if k.lower() in low or low in k.lower():
            return col
    return theme["default_provider"]


def truncate_text(draw: ImageDraw.ImageDraw, text: str, font: Any, max_w: int) -> str:
    if draw.textlength(text, font=font) <= max_w:
        return text
    s = text
    while len(s) > 1 and draw.textlength(s + "…", font=font) > max_w:
        s = s[:-1]
    return s + "…"


def nice_axis_ticks(max_val: float, count: int = 4) -> tuple[float, list[float]]:
    if max_val <= 0:
        return 1.0, [0.0]
    raw_step = max_val / count
    exp = 10 ** math.floor(math.log10(raw_step))
    frac = raw_step / exp
    if frac <= 1.0:
        step = 1.0 * exp
    elif frac <= 2.0:
        step = 2.0 * exp
    elif frac <= 2.5:
        step = 2.5 * exp
    elif frac <= 5.0:
        step = 5.0 * exp
    else:
        step = 10.0 * exp
    axis_max = max(max_val * 1.08, step * count)
    ticks = [i * step for i in range(count + 1) if i * step <= axis_max * 0.99]
    return axis_max, ticks


def draw_header(
    draw: ImageDraw.ImageDraw,
    fonts: Fonts,
    theme: dict[str, Any],
    chapter_idx: int,
    chapter_total: int,
    chapter_label: str,
    header_tag: str,
) -> None:
    f_mono = fonts.get("mono", 18)
    left_txt = f"{chapter_idx:02d} / {chapter_total:02d}    {chapter_label}"
    draw.text((96, 52), left_txt, font=f_mono, fill=theme["text_muted"])
    tw = draw.textlength(header_tag, font=f_mono)
    draw.text((W - 96 - tw, 52), header_tag, font=f_mono, fill=theme["text_muted"])
    draw.line((96, 96, W - 96, 96), fill=theme["hairline"], width=1)


def draw_progress_bar(draw: ImageDraw.ImageDraw, theme: dict[str, Any], progress: float) -> None:
    p = max(0.0, min(1.0, progress))
    bar_w = int(round(W * p))
    if bar_w > 0:
        draw.rectangle((0, H - 6, bar_w, H), fill=theme["accent"])


def draw_dot(draw: ImageDraw.ImageDraw, cx: int, cy: int, r: int, color: tuple[int, int, int]) -> None:
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color)


def collect_constellation_apps(cfg: dict[str, Any]) -> list[str]:
    picks: list[str] = []
    seen: set[str] = set()
    sources: list[str] = []
    if cfg.get("apps") and cfg["apps"].get("items"):
        sources.extend(a["name"] for a in cfg["apps"]["items"][:6])
    sc = cfg.get("showcase") or {}
    for bucket in ("rising", "utilities", "new_apps"):
        for item in sc.get(bucket) or []:
            sources.append(item["name"])
    if cfg.get("apps") and cfg["apps"].get("items"):
        sources.extend(a["name"] for a in cfg["apps"]["items"][6:10])
    for name in sources:
        low = name.lower()
        if low not in seen:
            seen.add(low)
            picks.append(name)
        if len(picks) == 9:
            break
    return picks


def render_intro(
    cfg: dict[str, Any],
    fonts: Fonts,
    theme: dict[str, Any],
    icons: IconResolver,
    t: float,
    overall_p: float,
) -> Image.Image:
    img = Image.new("RGB", (W, H), theme["bg"])
    draw = ImageDraw.Draw(img)

    p_enter = ease_out(t / 0.8)
    y_shift = int(round((1.0 - p_enter) * 16))

    machine = cfg.get("machine", "Mac")
    date_range = cfg.get("date_range", "")
    kicker = f"{machine}  ·  {date_range}" if date_range else machine
    draw.text((124, 260 + y_shift), kicker, font=fonts.get("mono", 20), fill=theme["text_muted"])

    title = str(cfg.get("title", "2026"))
    title_size = 164 if len(title) <= 6 else (112 if len(title) <= 14 else 88)
    draw.text((120, 308 + y_shift), title, font=fonts.get("serif", title_size, "Medium"), fill=theme["text_primary"])

    subtitle = str(cfg.get("subtitle", "Apps, AI models, and what changed this year"))
    sub_y = 500 if title_size >= 140 else 468
    draw.text((124, sub_y + y_shift), subtitle, font=fonts.get("sans", 32), fill=theme["text_secondary"])

    line_y = sub_y + 84
    draw.line((124, line_y, 1084, line_y), fill=theme["hairline"], width=1)

    # Dynamic headline metrics based on available chapters
    metrics: list[tuple[str, str, tuple[int, int, int]]] = []
    if cfg.get("apps") and cfg["apps"].get("items"):
        val_str, lbl_str = apps_headline_metric(cfg["apps"])
        metrics.append((val_str, lbl_str, theme["text_primary"]))
    if cfg.get("models") and cfg["models"].get("items"):
        toks = int(cfg["models"].get("total_tokens") or sum(m["tokens"] for m in cfg["models"]["items"]))
        metrics.append((fmt_tokens(toks), "local AI tokens", theme["text_primary"]))
    if cfg.get("spend") and cfg["spend"].get("providers"):
        provs = cfg["spend"]["providers"]
        paid = sum(float(p.get("paid_usd") or 0) for p in provs)
        api = sum(float(p.get("api_usd") or 0) for p in provs)
        if paid > 0 and api > 0:
            mult = api / paid
            metrics.append((f"{mult:.1f}x", "value vs API list price", theme["positive"]))
        elif api > 0:
            metrics.append((fmt_usd(api), "API list equivalent", theme["positive"]))

    mx = 124
    for idx, (val, lbl, col) in enumerate(metrics[:3]):
        mp = ease_out((t - 0.15 - idx * 0.10) / 0.55)
        my = line_y + 56 + int(round((1.0 - mp) * 12))
        draw.text((mx, my), val, font=fonts.get("mono", 52), fill=col)
        draw.text((mx, my + 68), lbl, font=fonts.get("sans", 20), fill=theme["text_muted"])
        mx += 332

    # Right 3x3 icon constellation if apps/showcase exist
    const_apps = collect_constellation_apps(cfg)
    if const_apps:
        icon_sz = 92
        gap = 68
        grid_x0 = 1316
        grid_y0 = 296
        for i, app_name in enumerate(const_apps[:9]):
            row, col_i = divmod(i, 3)
            ip = ease_out((t - 0.10 - i * 0.04) / 0.50)
            ix = grid_x0 + col_i * (icon_sz + gap)
            iy = grid_y0 + row * (icon_sz + gap) + int(round((1.0 - ip) * 14))
            ic = icons.get(app_name, icon_sz)
            img.paste(ic, (ix, iy), ic)

    credit = str(cfg.get("credit") or "").strip()
    if credit:
        draw.text((124, H - 56), credit, font=fonts.get("mono", 16), fill=theme["text_muted"])

    draw_progress_bar(draw, theme, overall_p)
    return img


def render_apps(
    cfg: dict[str, Any],
    fonts: Fonts,
    theme: dict[str, Any],
    icons: IconResolver,
    ch_idx: int,
    ch_tot: int,
    t: float,
    overall_p: float,
) -> Image.Image:
    img = Image.new("RGB", (W, H), theme["bg"])
    draw = ImageDraw.Draw(img)
    apps_cfg = cfg["apps"]
    items = apps_cfg["items"][:10]
    unit = str(apps_cfg.get("unit") or "hours").lower()

    draw_header(draw, fonts, theme, ch_idx, ch_tot, "Apps", cfg.get("header_tag", "Tech Stack Wrapped"))

    # Left editorial anchor
    draw.text((96, 160), f"{ch_idx:02d}", font=fonts.get("mono", 22), fill=theme["accent"])
    draw.text((96, 200), "Most used\napps", font=fonts.get("serif", 68, "Medium"), fill=theme["text_primary"], spacing=6)

    sub = apps_cfg.get("subtitle", "Active days" if unit == "days" else "Active time")
    dr = apps_cfg.get("date_range", "")
    draw.text((96, 384), sub, font=fonts.get("sans", 24), fill=theme["text_secondary"])
    if dr:
        draw.text((96, 420), dr, font=fonts.get("sans", 22), fill=theme["text_muted"])

    hero_val, _ = apps_headline_metric(apps_cfg)
    tot_apps = int(apps_cfg.get("total_apps") or len(items))
    draw.text((96, 512), hero_val, font=fonts.get("mono", 64), fill=theme["text_primary"])
    unit_caption = (
        f"active across {tot_apps} apps"
        if unit == "days"
        else (f"launches across {tot_apps} apps" if unit == "launches" else f"total across {tot_apps} apps")
    )
    draw.text((96, 592), unit_caption, font=fonts.get("mono", 19), fill=theme["text_muted"])

    footnote = apps_cfg.get("footnote", "")
    if footnote:
        draw.text((96, 944), footnote, font=fonts.get("sans", 18), fill=theme["text_muted"])

    # Vertical hairline divider
    draw.line((608, 152, 608, 976), fill=theme["hairline"], width=1)

    # Right descending bar chart
    max_h = max((app_metric_value(a) for a in items), default=1.0)
    axis_max, ticks = nice_axis_ticks(max_h, count=4)
    bar_x = 992
    bar_w = 688
    val_x = 1824

    # Vertical subtle gridlines & axis labels
    y_top = 152
    row_h = 80
    y_bot = y_top + len(items) * row_h
    f_axis = fonts.get("mono", 16)
    for tk in ticks:
        gx = bar_x + int(round((tk / axis_max) * bar_w))
        draw.line((gx, y_top, gx, y_bot - 8), fill=theme["grid"], width=1)
        lbl = fmt_app_tick(tk, unit)
        draw.text((gx, y_bot + 12), lbl, font=f_axis, fill=theme["text_muted"])

    f_rank = fonts.get("mono", 18)
    f_name = fonts.get("sans", 24)
    f_val = fonts.get("mono", 22)

    for i, app in enumerate(items):
        ry = y_top + i * row_h
        cy = ry + 32
        p = ease_out((t - 0.08 - i * 0.045) / 0.55)

        rank_str = str(i + 1)
        rw = draw.textlength(rank_str, font=f_rank)
        draw.text((684 - rw, cy - 10), rank_str, font=f_rank, fill=theme["text_muted"])

        ic = icons.get(app["name"], 40)
        img.paste(ic, (712, cy - 20), ic)

        label = truncate_text(draw, app["name"], f_name, 200)
        draw.text((772, cy - 14), label, font=f_name, fill=theme["text_primary"] if i == 0 else theme["text_secondary"])

        # Track + animated bar
        bh = 24
        by0 = cy - bh // 2
        draw.rounded_rectangle((bar_x, by0, bar_x + bar_w, by0 + bh), radius=6, fill=theme["track"])
        val_num = app_metric_value(app)
        fill_w = max(8, int(round((val_num / axis_max) * bar_w * p)))
        bar_col = theme["accent"] if i == 0 else theme["bar_muted"]
        if p > 0.01:
            draw.rounded_rectangle((bar_x, by0, bar_x + fill_w, by0 + bh), radius=6, fill=bar_col)

        vtxt = fmt_app_metric(val_num, unit)
        vw = draw.textlength(vtxt, font=f_val)
        draw.text((val_x - vw, cy - 12), vtxt, font=f_val, fill=theme["text_primary"] if i == 0 else theme["text_secondary"])

    draw_progress_bar(draw, theme, overall_p)
    return img


def render_models(
    cfg: dict[str, Any],
    fonts: Fonts,
    theme: dict[str, Any],
    ch_idx: int,
    ch_tot: int,
    t: float,
    overall_p: float,
) -> Image.Image:
    img = Image.new("RGB", (W, H), theme["bg"])
    draw = ImageDraw.Draw(img)
    m_cfg = cfg["models"]
    items = m_cfg["items"][:10]

    draw_header(draw, fonts, theme, ch_idx, ch_tot, "Models", cfg.get("header_tag", "Tech Stack Wrapped"))

    # Left anchor
    draw.text((96, 160), f"{ch_idx:02d}", font=fonts.get("mono", 22), fill=theme["accent"])
    draw.text((96, 200), "Most used\nmodels", font=fonts.get("serif", 68, "Medium"), fill=theme["text_primary"], spacing=6)

    sub = m_cfg.get("subtitle", "Local AI sessions")
    dr = m_cfg.get("date_range", "")
    draw.text((96, 384), sub, font=fonts.get("sans", 24), fill=theme["text_secondary"])
    if dr:
        draw.text((96, 420), dr, font=fonts.get("sans", 22), fill=theme["text_muted"])

    tot_tok = int(m_cfg.get("total_tokens") or sum(m["tokens"] for m in items))
    tot_models = int(m_cfg.get("total_models") or len(items))
    draw.text((96, 512), fmt_tokens(tot_tok), font=fonts.get("mono", 64), fill=theme["text_primary"])
    draw.text((96, 592), f"tokens across {tot_models} models", font=fonts.get("mono", 19), fill=theme["text_muted"])

    # Provider legend (unique providers appearing in top 10)
    seen_p: list[str] = []
    for it in items:
        pr = it.get("provider", "Other")
        if pr not in seen_p:
            seen_p.append(pr)
    ly = 740
    for pr in seen_p[:6]:
        draw_dot(draw, 102, ly + 10, 5, provider_color(theme, pr))
        draw.text((120, ly - 2), pr, font=fonts.get("sans", 19), fill=theme["text_muted"])
        ly += 36

    draw.line((608, 152, 608, 976), fill=theme["hairline"], width=1)

    max_tok = max((float(m["tokens"]) for m in items), default=1.0)
    use_b = max_tok >= 1e9
    scale = 1e9 if use_b else 1e6
    unit = "B" if use_b else "M"
    axis_max, ticks = nice_axis_ticks(max_tok / scale, count=4)
    bar_x = 1040
    bar_w = 640
    val_x = 1824

    y_top = 152
    row_h = 80
    y_bot = y_top + len(items) * row_h
    f_axis = fonts.get("mono", 16)
    for tk in ticks:
        gx = bar_x + int(round((tk / axis_max) * bar_w))
        draw.line((gx, y_top, gx, y_bot - 8), fill=theme["grid"], width=1)
        lbl = f"{int(round(tk))}{unit}" if tk == int(tk) else f"{tk:.1f}{unit}"
        draw.text((gx, y_bot + 12), lbl, font=f_axis, fill=theme["text_muted"])

    f_rank = fonts.get("mono", 18)
    f_name = fonts.get("sans", 24)
    f_val = fonts.get("mono", 22)

    for i, m in enumerate(items):
        ry = y_top + i * row_h
        cy = ry + 32
        p = ease_out((t - 0.08 - i * 0.045) / 0.55)

        rank_str = str(i + 1)
        rw = draw.textlength(rank_str, font=f_rank)
        draw.text((684 - rw, cy - 10), rank_str, font=f_rank, fill=theme["text_muted"])

        draw_dot(draw, 716, cy, 5, provider_color(theme, m.get("provider", "Other")))

        label = truncate_text(draw, m["name"], f_name, 280)
        draw.text((740, cy - 14), label, font=f_name, fill=theme["text_primary"] if i == 0 else theme["text_secondary"])

        bh = 24
        by0 = cy - bh // 2
        draw.rounded_rectangle((bar_x, by0, bar_x + bar_w, by0 + bh), radius=6, fill=theme["track"])
        val_scaled = float(m["tokens"]) / scale
        fill_w = max(8, int(round((val_scaled / axis_max) * bar_w * p)))
        bar_col = theme["accent"] if i == 0 else theme["bar_muted"]
        if p > 0.01:
            draw.rounded_rectangle((bar_x, by0, bar_x + fill_w, by0 + bh), radius=6, fill=bar_col)

        vtxt = fmt_tokens(m["tokens"])
        vw = draw.textlength(vtxt, font=f_val)
        draw.text((val_x - vw, cy - 12), vtxt, font=f_val, fill=theme["text_primary"] if i == 0 else theme["text_secondary"])

    draw_progress_bar(draw, theme, overall_p)
    return img


def render_spend(
    cfg: dict[str, Any],
    fonts: Fonts,
    theme: dict[str, Any],
    ch_idx: int,
    ch_tot: int,
    t: float,
    overall_p: float,
) -> Image.Image:
    img = Image.new("RGB", (W, H), theme["bg"])
    draw = ImageDraw.Draw(img)
    s_cfg = cfg["spend"]
    providers = sorted(s_cfg["providers"], key=lambda x: float(x.get("api_usd") or 0), reverse=True)[:6]

    draw_header(draw, fonts, theme, ch_idx, ch_tot, "Spend", cfg.get("header_tag", "Tech Stack Wrapped"))

    tot_paid = sum(float(p.get("paid_usd") or 0) for p in providers)
    tot_api = sum(float(p.get("api_usd") or 0) for p in providers)
    mult = (tot_api / tot_paid) if tot_paid > 0 else 0.0
    saved = max(0.0, tot_api - tot_paid)
    pct_less = int(round((saved / tot_api) * 100)) if tot_api > 0 else 0

    # Left editorial anchor
    draw.text((96, 160), f"{ch_idx:02d}", font=fonts.get("mono", 22), fill=theme["accent"])
    draw.text((96, 200), "Paid vs\nAPI cost", font=fonts.get("serif", 68, "Medium"), fill=theme["text_primary"], spacing=6)

    if mult > 0:
        draw.text((96, 392), f"{mult:.1f}x", font=fonts.get("mono", 88), fill=theme["positive"])
        draw.text((96, 488), f"{fmt_usd(saved)} saved · {pct_less}% less than API", font=fonts.get("sans", 22), fill=theme["positive"])
    else:
        draw.text((96, 392), fmt_usd(tot_api), font=fonts.get("mono", 72), fill=theme["positive"])
        draw.text((96, 488), "API list equivalent", font=fonts.get("sans", 22), fill=theme["text_secondary"])

    draw.line((96, 548, 532, 548), fill=theme["hairline"], width=1)

    draw.text((96, 588), "Subscriptions paid", font=fonts.get("sans", 19), fill=theme["text_muted"])
    draw.text((96, 620), fmt_usd(tot_paid), font=fonts.get("mono", 44), fill=theme["text_primary"])
    p_lbl = s_cfg.get("period_label", "")
    draw.text((96, 676), f"{len(providers)} plans {p_lbl}".strip(), font=fonts.get("mono", 18), fill=theme["text_muted"])

    draw.text((96, 748), "API list equivalent", font=fonts.get("sans", 19), fill=theme["text_muted"])
    draw.text((96, 780), fmt_usd(tot_api), font=fonts.get("mono", 44), fill=theme["text_primary"])
    foot = s_cfg.get("footnote", "")
    if foot:
        draw.text((96, 836), foot, font=fonts.get("mono", 18), fill=theme["text_muted"])

    draw.line((608, 152, 608, 976), fill=theme["hairline"], width=1)

    # Right header + legend
    draw.text((656, 156), "Breakdown by provider", font=fonts.get("sans", 19), fill=theme["text_muted"])
    draw.rounded_rectangle((1464, 160, 1478, 174), radius=4, fill=theme["accent"])
    draw.text((1488, 156), "API equiv", font=fonts.get("mono", 18), fill=theme["text_secondary"])
    draw.rounded_rectangle((1604, 160, 1618, 174), radius=4, fill=theme["positive"])
    draw.text((1628, 156), "Paid", font=fonts.get("mono", 18), fill=theme["text_secondary"])

    max_v = max((max(float(p.get("api_usd") or 0), float(p.get("paid_usd") or 0)) for p in providers), default=100.0)
    axis_max, ticks = nice_axis_ticks(max_v, count=4)
    bar_x = 1008
    bar_w = 656
    val_x = 1824

    y_top = 212
    row_h = min(144, int(720 / max(1, len(providers))))
    y_bot = y_top + len(providers) * row_h

    f_axis = fonts.get("mono", 16)
    for tk in ticks:
        gx = bar_x + int(round((tk / axis_max) * bar_w))
        draw.line((gx, y_top, gx, y_bot - 12), fill=theme["grid"], width=1)
        if tk >= 1000:
            kv = tk / 1000.0
            lbl = f"${int(kv)}k" if kv == int(kv) else f"${kv:.1f}k"
        else:
            lbl = f"${int(round(tk))}"
        draw.text((gx, y_bot + 16), lbl, font=f_axis, fill=theme["text_muted"])

    f_name = fonts.get("sans", 26)
    f_plan = fonts.get("sans", 18)
    f_api = fonts.get("mono", 24)
    f_paid = fonts.get("mono", 20)

    for i, pr in enumerate(providers):
        ry = y_top + i * row_h
        if i > 0:
            draw.line((656, ry - 12, 1824, ry - 12), fill=theme["hairline"], width=1)
        p = ease_out((t - 0.10 - i * 0.08) / 0.55)

        draw_dot(draw, 664, ry + 38, 6, provider_color(theme, pr.get("provider") or pr["name"]))
        draw.text((688, ry + 22), pr["name"], font=f_name, fill=theme["text_primary"])
        plan_txt = truncate_text(draw, pr.get("plan", ""), f_plan, 290)
        draw.text((688, ry + 60), plan_txt, font=f_plan, fill=theme["text_muted"])

        # API equiv bar (top)
        api_v = float(pr.get("api_usd") or 0)
        paid_v = float(pr.get("paid_usd") or 0)
        draw.rounded_rectangle((bar_x, ry + 24, bar_x + bar_w, ry + 44), radius=5, fill=theme["track"])
        if api_v > 0 and p > 0.01:
            aw = max(8, int(round((api_v / axis_max) * bar_w * p)))
            draw.rounded_rectangle((bar_x, ry + 24, bar_x + aw, ry + 44), radius=5, fill=theme["accent"] if i == 0 else theme["bar_muted"])

        # Paid bar (bottom)
        draw.rounded_rectangle((bar_x, ry + 56, bar_x + bar_w, ry + 72), radius=4, fill=theme["track"])
        if paid_v > 0 and p > 0.01:
            pw = max(6, int(round((paid_v / axis_max) * bar_w * p)))
            draw.rounded_rectangle((bar_x, ry + 56, bar_x + pw, ry + 72), radius=4, fill=theme["positive"])

        api_txt = fmt_usd(api_v, estimated=bool(pr.get("estimated"))) if api_v > 0 else "unlogged"
        aw_t = draw.textlength(api_txt, font=f_api)
        draw.text((val_x - aw_t, ry + 20), api_txt, font=f_api, fill=theme["text_primary"] if i == 0 else theme["text_secondary"])

        paid_txt = fmt_usd(paid_v)
        pw_t = draw.textlength(paid_txt, font=f_paid)
        draw.text((val_x - pw_t, ry + 54), paid_txt, font=f_paid, fill=theme["positive"])

    draw_progress_bar(draw, theme, overall_p)
    return img


def render_showcase(
    cfg: dict[str, Any],
    fonts: Fonts,
    theme: dict[str, Any],
    icons: IconResolver,
    ch_idx: int,
    ch_tot: int,
    t: float,
    overall_p: float,
) -> Image.Image:
    img = Image.new("RGB", (W, H), theme["bg"])
    draw = ImageDraw.Draw(img)
    sc = cfg["showcase"]

    title = sc.get("title", "Utilities, new & rising")
    draw_header(draw, fonts, theme, ch_idx, ch_tot, title, cfg.get("header_tag", "Tech Stack Wrapped"))

    draw.text((96, 128), f"{ch_idx:02d}", font=fonts.get("mono", 20), fill=theme["accent"])
    draw.text((96, 156), title, font=fonts.get("serif", 56, "Medium"), fill=theme["text_primary"])
    count_note = sc.get("count_note", "")
    if count_note:
        cw = draw.textlength(count_note, font=fonts.get("sans", 22))
        draw.text((W - 96 - cw, 192), count_note, font=fonts.get("sans", 22), fill=theme["text_secondary"])

    utilities = (sc.get("utilities") or [])[:10]
    new_apps = (sc.get("new_apps") or [])[:5]
    rising = (sc.get("rising") or [])[:4]

    # Top shelf: Menubar & utilities (2x5)
    y_cursor = 264
    if utilities:
        draw.text((96, y_cursor), "Menubar & utilities", font=fonts.get("sans", 22), fill=theme["text_primary"])
        unote = sc.get("utilities_header_note", f"{len(utilities)} tools")
        uw = draw.textlength(unote, font=fonts.get("mono", 18))
        draw.text((W - 96 - uw, y_cursor + 2), unote, font=fonts.get("mono", 18), fill=theme["text_muted"])
        draw.line((96, y_cursor + 36, W - 96, y_cursor + 36), fill=theme["hairline"], width=1)

        col_w = 344
        f_uname = fonts.get("sans", 21)
        f_urole = fonts.get("sans", 16)
        f_uoss = fonts.get("mono", 14)

        for i, item in enumerate(utilities):
            r, c = divmod(i, 5)
            p = ease_out((t - 0.05 - i * 0.03) / 0.45)
            x0 = 96 + c * col_w
            y0 = y_cursor + 64 + r * 144 + int(round((1.0 - p) * 10))
            ic = icons.get(item["name"], 52)
            img.paste(ic, (x0, y0), ic)
            tx = x0 + 68
            draw.text((tx, y0), truncate_text(draw, item["name"], f_uname, 252), font=f_uname, fill=theme["text_primary"])
            if item.get("role"):
                draw.text((tx, y0 + 28), truncate_text(draw, item["role"], f_urole, 256), font=f_urole, fill=theme["text_secondary"])
            if item.get("open_source"):
                draw.text((tx, y0 + 52), "open source", font=f_uoss, fill=theme["text_muted"])
        util_rows = (len(utilities) + 4) // 5
        y_cursor += 360 if util_rows >= 2 else 216

    # Bottom split: New apps (left) + Rising stars (right)
    has_new = bool(new_apps)
    has_rising = bool(rising)
    if has_new and has_rising:
        left_x0, left_x1 = 96, 1112
        right_x0, right_x1 = 1172, W - 96
        draw.line((1142, y_cursor, 1142, H - 64), fill=theme["hairline"], width=1)
    elif has_new:
        left_x0, left_x1 = 96, W - 96
        right_x0, right_x1 = 0, 0
    else:
        left_x0, left_x1 = 0, 0
        right_x0, right_x1 = 96, W - 96

    if has_new:
        draw.text((left_x0, y_cursor), "New apps", font=fonts.get("sans", 22), fill=theme["text_primary"])
        nnote = sc.get("new_apps_note", f"{len(new_apps)} additions")
        nw = draw.textlength(nnote, font=fonts.get("mono", 17))
        draw.text((left_x1 - nw, y_cursor + 3), nnote, font=fonts.get("mono", 17), fill=theme["text_muted"])
        draw.line((left_x0, y_cursor + 36, left_x1, y_cursor + 36), fill=theme["hairline"], width=1)

        span_w = left_x1 - left_x0
        step_x = span_w // max(1, len(new_apps))
        f_ndate = fonts.get("mono", 15)
        f_nname = fonts.get("sans", 21)
        f_nrole = fonts.get("sans", 16)
        f_nmeta = fonts.get("mono", 15)

        for i, item in enumerate(new_apps):
            p = ease_out((t - 0.25 - i * 0.05) / 0.45)
            x0 = left_x0 + i * step_x
            y0 = y_cursor + 64 + int(round((1.0 - p) * 12))
            if item.get("date"):
                draw.text((x0, y0), item["date"], font=f_ndate, fill=theme["text_muted"])
            ic = icons.get(item["name"], 76)
            img.paste(ic, (x0, y0 + 28), ic)
            draw.text((x0, y0 + 124), truncate_text(draw, item["name"], f_nname, step_x - 16), font=f_nname, fill=theme["text_primary"])
            # Simple two-line role wrap
            role = item.get("role", "")
            words = role.split()
            lines: list[str] = []
            cur = ""
            for w in words:
                cand = f"{cur} {w}".strip()
                if draw.textlength(cand, font=f_nrole) <= step_x - 20:
                    cur = cand
                else:
                    if cur:
                        lines.append(cur)
                    cur = w
            if cur:
                lines.append(cur)
            for li, ln in enumerate(lines[:2]):
                draw.text((x0, y0 + 156 + li * 22), ln, font=f_nrole, fill=theme["text_secondary"])
            if item.get("meta"):
                draw.text((x0, y0 + 208), truncate_text(draw, item["meta"], f_nmeta, step_x - 16), font=f_nmeta, fill=theme["text_muted"])

    if has_rising:
        draw.text((right_x0, y_cursor), "Rising stars", font=fonts.get("sans", 22), fill=theme["text_primary"])
        rnote = sc.get("rising_note", f"{len(rising)} picks")
        rw = draw.textlength(rnote, font=fonts.get("mono", 17))
        draw.text((right_x1 - rw, y_cursor + 3), rnote, font=fonts.get("mono", 17), fill=theme["text_muted"])
        draw.line((right_x0, y_cursor + 36, right_x1, y_cursor + 36), fill=theme["hairline"], width=1)

        f_rname = fonts.get("sans", 24)
        f_rrole = fonts.get("sans", 17)
        f_rstat = fonts.get("mono", 20)
        f_rdate = fonts.get("mono", 15)
        r_step = min(104, int(312 / max(1, len(rising))))

        for i, item in enumerate(rising):
            p = ease_out((t - 0.30 - i * 0.06) / 0.45)
            y0 = y_cursor + 64 + i * r_step + int(round((1.0 - p) * 12))
            if i > 0:
                draw.line((right_x0, y0 - 16, right_x1, y0 - 16), fill=theme["hairline"], width=1)
            ic = icons.get(item["name"], 64)
            img.paste(ic, (right_x0, y0), ic)
            tx = right_x0 + 84
            draw.text((tx, y0 + 4), item["name"], font=f_rname, fill=theme["text_primary"])
            if item.get("role"):
                draw.text((tx, y0 + 38), truncate_text(draw, item["role"], f_rrole, 320), font=f_rrole, fill=theme["text_secondary"])
            stat = item.get("stat", "")
            if stat:
                scol = theme["accent"] if (item.get("accent") or i == 0) else theme["text_primary"]
                sw = draw.textlength(stat, font=f_rstat)
                draw.text((right_x1 - sw, y0 + 8), stat, font=f_rstat, fill=scol)
            if item.get("date"):
                dw = draw.textlength(item["date"], font=f_rdate)
                draw.text((right_x1 - dw, y0 + 40), item["date"], font=f_rdate, fill=theme["text_muted"])

    draw_progress_bar(draw, theme, overall_p)
    return img


def render_summary_card(
    cfg: dict[str, Any],
    fonts: Fonts,
    theme: dict[str, Any],
    icons: IconResolver,
) -> Image.Image:
    """Single 1600x900 shareable PNG summary card (great for X, LinkedIn, GitHub READMEs)."""
    cw, ch = 1600, 900
    img = Image.new("RGB", (cw, ch), theme["bg"])
    draw = ImageDraw.Draw(img)

    # Top running header
    f_mono_sm = fonts.get("mono", 16)
    machine = cfg.get("machine", "Mac")
    date_range = cfg.get("date_range", "")
    left_hdr = f"{machine}  ·  {date_range}" if date_range else machine
    right_hdr = cfg.get("header_tag", "Tech Stack Wrapped")
    draw.text((64, 44), left_hdr, font=f_mono_sm, fill=theme["text_muted"])
    rw = draw.textlength(right_hdr, font=f_mono_sm)
    draw.text((cw - 64 - rw, 44), right_hdr, font=f_mono_sm, fill=theme["text_muted"])
    draw.line((64, 80, cw - 64, 80), fill=theme["hairline"], width=1)

    # Left hero column (x: 64..620)
    title = str(cfg.get("title", "2026"))
    tsize = 128 if len(title) <= 6 else (84 if len(title) <= 14 else 64)
    draw.text((64, 116), title, font=fonts.get("serif", tsize, "Medium"), fill=theme["text_primary"])
    sub = truncate_text(draw, str(cfg.get("subtitle", "")), fonts.get("sans", 22), 540)
    draw.text((64, 260 if tsize >= 110 else 224), sub, font=fonts.get("sans", 22), fill=theme["text_secondary"])

    draw.line((64, 320, 588, 320), fill=theme["hairline"], width=1)

    # Big spend / headline block
    y_stat = 356
    if cfg.get("spend") and cfg["spend"].get("providers"):
        provs = cfg["spend"]["providers"]
        paid = sum(float(p.get("paid_usd") or 0) for p in provs)
        api = sum(float(p.get("api_usd") or 0) for p in provs)
        if paid > 0 and api > 0:
            mult = api / paid
            saved = max(0.0, api - paid)
            draw.text((64, y_stat), f"{mult:.1f}x", font=fonts.get("mono", 80), fill=theme["positive"])
            draw.text((64, y_stat + 92), f"{fmt_usd(paid)} paid · {fmt_usd(api)} API equiv", font=fonts.get("mono", 20), fill=theme["text_primary"])
            draw.text((64, y_stat + 124), f"{fmt_usd(saved)} saved vs list API rates", font=fonts.get("sans", 18), fill=theme["positive"])
            y_stat += 188
    elif cfg.get("models") and cfg["models"].get("items"):
        toks = int(cfg["models"].get("total_tokens") or sum(m["tokens"] for m in cfg["models"]["items"]))
        draw.text((64, y_stat), fmt_tokens(toks), font=fonts.get("mono", 72), fill=theme["accent"])
        draw.text((64, y_stat + 88), "local AI tokens logged", font=fonts.get("sans", 20), fill=theme["text_secondary"])
        y_stat += 156

    draw.line((64, y_stat, 588, y_stat), fill=theme["hairline"], width=1)
    y_stat += 32

    # Two compact secondary stats
    sec_stats: list[tuple[str, str]] = []
    if cfg.get("apps") and cfg["apps"].get("items"):
        hero_val, _ = apps_headline_metric(cfg["apps"])
        sec_stats.append((hero_val, f"{cfg['apps'].get('total_apps', len(cfg['apps']['items']))} apps tracked"))
    if cfg.get("models") and cfg["models"].get("items"):
        toks = int(cfg["models"].get("total_tokens") or sum(m["tokens"] for m in cfg["models"]["items"]))
        sec_stats.append((fmt_tokens(toks), f"{cfg['models'].get('total_models', len(cfg['models']['items']))} AI models"))

    sx = 64
    for val, lbl in sec_stats[:2]:
        draw.text((sx, y_stat), val, font=fonts.get("mono", 40), fill=theme["text_primary"])
        draw.text((sx, y_stat + 52), lbl, font=fonts.get("sans", 17), fill=theme["text_muted"])
        sx += 276

    # Vertical divider
    draw.line((628, 120, 628, ch - 84), fill=theme["hairline"], width=1)

    # Right side: Top Apps + Top Models stacked cleanly (or Top Models full height if no apps)
    rx = 676
    right_w = cw - 64 - rx
    has_apps = bool(cfg.get("apps") and cfg["apps"].get("items"))
    has_models = bool(cfg.get("models") and cfg["models"].get("items"))

    ry = 124
    if has_apps:
        items = cfg["apps"]["items"][:5]
        unit = str(cfg["apps"].get("unit") or "hours").lower()
        draw.text((rx, ry), "Top apps", font=fonts.get("sans", 20), fill=theme["text_primary"])
        aw_lbl = cfg["apps"].get("date_range", "")
        if aw_lbl:
            lw = draw.textlength(aw_lbl, font=f_mono_sm)
            draw.text((cw - 64 - lw, ry + 3), aw_lbl, font=f_mono_sm, fill=theme["text_muted"])
        ry += 40
        max_h = max((app_metric_value(a) for a in items), default=1.0)
        bar_x = rx + 264
        bar_w = right_w - 364
        for i, app in enumerate(items):
            cy = ry + i * 56 + 20
            ic = icons.get(app["name"], 32)
            img.paste(ic, (rx, cy - 16), ic)
            draw.text((rx + 46, cy - 11), truncate_text(draw, app["name"], fonts.get("sans", 20), 204), font=fonts.get("sans", 20), fill=theme["text_primary"] if i == 0 else theme["text_secondary"])
            draw.rounded_rectangle((bar_x, cy - 8, bar_x + bar_w, cy + 8), radius=4, fill=theme["track"])
            val_num = app_metric_value(app)
            fw = max(6, int(round((val_num / max_h) * bar_w)))
            draw.rounded_rectangle((bar_x, cy - 8, bar_x + fw, cy + 8), radius=4, fill=theme["accent"] if i == 0 else theme["bar_muted"])
            vt = fmt_app_metric(val_num, unit)
            vw = draw.textlength(vt, font=fonts.get("mono", 18))
            draw.text((cw - 64 - vw, cy - 10), vt, font=fonts.get("mono", 18), fill=theme["text_primary"] if i == 0 else theme["text_secondary"])
        ry += len(items) * 56 + 36
        if has_models:
            draw.line((rx, ry - 16, cw - 64, ry - 16), fill=theme["hairline"], width=1)

    if has_models:
        limit = 5 if has_apps else 8
        items = cfg["models"]["items"][:limit]
        draw.text((rx, ry), "Top AI models", font=fonts.get("sans", 20), fill=theme["text_primary"])
        m_lbl = cfg["models"].get("date_range", "")
        if m_lbl:
            lw = draw.textlength(m_lbl, font=f_mono_sm)
            draw.text((cw - 64 - lw, ry + 3), m_lbl, font=f_mono_sm, fill=theme["text_muted"])
        ry += 40
        max_t = max((float(m["tokens"]) for m in items), default=1.0)
        bar_x = rx + 264
        bar_w = right_w - 364
        step = 56 if has_apps else 68
        for i, m in enumerate(items):
            cy = ry + i * step + 20
            draw_dot(draw, rx + 8, cy, 5, provider_color(theme, m.get("provider", "Other")))
            draw.text((rx + 26, cy - 11), truncate_text(draw, m["name"], fonts.get("sans", 20), 224), font=fonts.get("sans", 20), fill=theme["text_primary"] if i == 0 else theme["text_secondary"])
            draw.rounded_rectangle((bar_x, cy - 8, bar_x + bar_w, cy + 8), radius=4, fill=theme["track"])
            fw = max(6, int(round((float(m["tokens"]) / max_t) * bar_w)))
            draw.rounded_rectangle((bar_x, cy - 8, bar_x + fw, cy + 8), radius=4, fill=theme["accent"] if i == 0 else theme["bar_muted"])
            vt = fmt_tokens(m["tokens"])
            vw = draw.textlength(vt, font=fonts.get("mono", 18))
            draw.text((cw - 64 - vw, cy - 10), vt, font=fonts.get("mono", 18), fill=theme["text_primary"] if i == 0 else theme["text_secondary"])

    # Footer
    draw.line((64, ch - 64, cw - 64, ch - 64), fill=theme["hairline"], width=1)
    credit = str(cfg.get("credit") or "").strip()
    if credit:
        draw.text((64, ch - 44), credit, font=fonts.get("mono", 15), fill=theme["text_muted"])
    tag = "100% local · generated from on-device logs"
    tw = draw.textlength(tag, font=fonts.get("mono", 15))
    draw.text((cw - 64 - tw, ch - 44), tag, font=fonts.get("mono", 15), fill=theme["text_muted"])

    # Bottom ember bar accent
    draw.rectangle((0, ch - 5, cw, ch), fill=theme["accent"])
    return img


def build_scenes(cfg: dict[str, Any]) -> list[tuple[str, float]]:
    """Build ordered list of (scene_kind, duration_sec) skipping any omitted chapter."""
    scenes: list[tuple[str, float]] = [("intro", 4.2)]
    if cfg.get("apps") and cfg["apps"].get("items"):
        scenes.append(("apps", 5.8))
    if cfg.get("models") and cfg["models"].get("items"):
        scenes.append(("models", 5.8))
    if cfg.get("spend") and cfg["spend"].get("providers"):
        scenes.append(("spend", 5.8))
    sc = cfg.get("showcase")
    if sc and (sc.get("utilities") or sc.get("new_apps") or sc.get("rising")):
        scenes.append(("showcase", 6.2))
    return scenes


def collect_all_app_names(cfg: dict[str, Any]) -> list[str]:
    names: list[str] = []
    if cfg.get("apps") and cfg["apps"].get("items"):
        names.extend(a["name"] for a in cfg["apps"]["items"])
    sc = cfg.get("showcase") or {}
    for k in ("utilities", "new_apps", "rising"):
        for it in sc.get(k) or []:
            names.append(it["name"])
    return names


def render_scene_frame(
    kind: str,
    cfg: dict[str, Any],
    fonts: Fonts,
    theme: dict[str, Any],
    icons: IconResolver,
    ch_map: dict[str, int],
    ch_tot: int,
    t: float,
    overall_p: float,
) -> Image.Image:
    if kind == "intro":
        return render_intro(cfg, fonts, theme, icons, t, overall_p)
    if kind == "apps":
        return render_apps(cfg, fonts, theme, icons, ch_map["apps"], ch_tot, t, overall_p)
    if kind == "models":
        return render_models(cfg, fonts, theme, ch_map["models"], ch_tot, t, overall_p)
    if kind == "spend":
        return render_spend(cfg, fonts, theme, ch_map["spend"], ch_tot, t, overall_p)
    if kind == "showcase":
        return render_showcase(cfg, fonts, theme, icons, ch_map["showcase"], ch_tot, t, overall_p)
    raise ValueError(f"Unknown scene: {kind}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Render Tech Stack Wrapped into 1080p MP4, GIF, and PNG summary card.")
    parser.add_argument("--config", required=True, help="Path to wrapped-config.json")
    parser.add_argument("--preview-frames", action="store_true", help="Also save one steady-state PNG per scene")
    args = parser.parse_args()

    cfg_path = Path(args.config)
    if not cfg_path.exists():
        print(f"Error: config file not found: {cfg_path}", file=sys.stderr)
        return 2

    with cfg_path.open("r", encoding="utf-8") as fh:
        cfg = json.load(fh)

    theme_name = str(cfg.get("theme", "dark")).lower()
    theme = THEMES.get(theme_name, THEMES["dark"])
    dark_theme = theme_name != "light"

    out_dir = Path(cfg.get("output_dir", "output"))
    out_dir.mkdir(parents=True, exist_ok=True)
    basename = str(cfg.get("output_basename", "tech-stack-wrapped"))
    formats = [str(f).lower() for f in (cfg.get("formats") or ["mp4", "png"])]

    fonts = Fonts()
    icons = IconResolver(
        cache_dir=out_dir / ".icon-cache",
        dark_theme=dark_theme,
        custom_paths=cfg.get("icon_overrides") or {},
        icon_style=str(cfg.get("icon_style", "auto")),
    )
    icons.prefetch(collect_all_app_names(cfg))

    scenes = build_scenes(cfg)
    chapters = [s for s, _ in scenes if s != "intro"]
    ch_map = {name: idx + 1 for idx, name in enumerate(chapters)}
    ch_tot = len(chapters)

    written: list[Path] = []

    # 1. PNG Summary Card (always works without ffmpeg)
    if "png" in formats:
        card_img = render_summary_card(cfg, fonts, theme, icons)
        card_path = out_dir / f"{basename}-card.png"
        card_img.save(card_path, format="PNG", optimize=True)
        written.append(card_path)
        print(f"Wrote PNG summary card: {card_path}")

    # Optional per-scene preview frames
    if args.preview_frames:
        prev_dir = out_dir / "frames"
        prev_dir.mkdir(parents=True, exist_ok=True)
        for idx, (kind, dur) in enumerate(scenes):
            p = (idx + 0.5) / max(1, len(scenes))
            fr = render_scene_frame(kind, cfg, fonts, theme, icons, ch_map, ch_tot, dur * 0.7, p)
            fp = prev_dir / f"{idx:02d}-{kind}.png"
            fr.save(fp, format="PNG")
            written.append(fp)
        print(f"Wrote {len(scenes)} steady-state scene frames to: {prev_dir}")

    # 2. 1080p MP4 (and optional GIF derived from MP4)
    want_mp4 = "mp4" in formats
    want_gif = "gif" in formats
    if want_mp4 or want_gif:
        ffmpeg_bin = shutil.which("ffmpeg")
        if not ffmpeg_bin:
            print(
                "Warning: ffmpeg not found; skipped MP4/GIF rendering. Install with `brew install ffmpeg` and re-run.",
                file=sys.stderr,
            )
            if not written:
                card_img = render_summary_card(cfg, fonts, theme, icons)
                card_path = out_dir / f"{basename}-card.png"
                card_img.save(card_path, format="PNG", optimize=True)
                print(f"Fallback PNG summary card written: {card_path}")
            return 0

        mp4_path = out_dir / f"{basename}.mp4"
        fade_sec = 0.35
        fade_frames = int(round(fade_sec * FPS))
        total_sec = sum(d for _, d in scenes)
        total_frames = sum(int(round(d * FPS)) for _, d in scenes)

        cmd = [
            ffmpeg_bin,
            "-y",
            "-f",
            "rawvideo",
            "-vcodec",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{W}x{H}",
            "-r",
            str(FPS),
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(mp4_path),
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        assert proc.stdin is not None

        frame_idx = 0
        prev_tail: Image.Image | None = None
        try:
            for s_idx, (kind, dur) in enumerate(scenes):
                n_frames = int(round(dur * FPS))
                # Cache static tail frame once animation finishes (~1.5s) to speed up rendering dramatically
                static_img: Image.Image | None = None
                for f in range(n_frames):
                    t_local = f / FPS
                    overall_p = frame_idx / max(1, total_frames - 1)
                    if t_local <= 1.65:
                        cur = render_scene_frame(kind, cfg, fonts, theme, icons, ch_map, ch_tot, t_local, overall_p)
                        static_img = None
                    else:
                        if static_img is None:
                            static_img = render_scene_frame(kind, cfg, fonts, theme, icons, ch_map, ch_tot, 2.0, overall_p)
                        # Only update bottom 6px progress bar on static hold frames
                        cur = static_img.copy()
                        draw_progress_bar(ImageDraw.Draw(cur), theme, overall_p)

                    if prev_tail is not None and f < fade_frames:
                        alpha = ease_out((f + 1) / fade_frames)
                        out_img = Image.blend(prev_tail, cur, alpha)
                    else:
                        out_img = cur

                    proc.stdin.write(out_img.tobytes())
                    frame_idx += 1
                    if f == n_frames - 1:
                        prev_tail = cur
            proc.stdin.close()
            err = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
            rc = proc.wait()
            if rc != 0:
                print(f"Error: ffmpeg failed (exit {rc}):\n{err[-600:]}", file=sys.stderr)
                return 1
        except Exception:
            proc.kill()
            raise

        size_mb = mp4_path.stat().st_size / (1024 * 1024)
        print(f"Wrote 1080p MP4 ({total_sec:.1f}s, {size_mb:.2f} MB): {mp4_path}")

        if want_gif:
            gif_path = out_dir / f"{basename}.gif"
            gif_cmd = [
                ffmpeg_bin,
                "-y",
                "-i",
                str(mp4_path),
                "-vf",
                "fps=20,scale=960:-1:flags=lanczos,split[s0][s1];[s0]palettegen=max_colors=128:stats_mode=diff[p];[s1][p]paletteuse=dither=bayer:bayer_scale=3",
                str(gif_path),
            ]
            res = subprocess.run(gif_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            if res.returncode == 0:
                gmb = gif_path.stat().st_size / (1024 * 1024)
                print(f"Wrote GIF ({gmb:.2f} MB): {gif_path}")
            else:
                print(f"Warning: GIF encode failed: {res.stderr.decode(errors='ignore')[-300:]}", file=sys.stderr)

        if not want_mp4 and mp4_path.exists():
            mp4_path.unlink(missing_ok=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
