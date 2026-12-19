#!/usr/bin/env python3
"""
Cross-platform app icon extractor and optical normalizer for Tech Stack Wrapped.

- macOS: extracts native .app icons via AppKit (NSWorkspace, resolving symlinks
  so system apps like Safari render cleanly without alias badges) in one batch call.
- Linux: reads .desktop Icon= entries and searches Papirus, Adwaita, Breeze,
  hicolor, Flatpak, Snap, and pixmaps PNG directories, keeping free-form silhouettes.
- Windows: extracts native .exe and Start Menu .lnk icons via built-in PowerShell
  (System.Drawing.Icon::ExtractAssociatedIcon) and frames icons with Fluent geometry.
- Fallback: renders clean OS-matched typographic monogram tiles when an icon is missing.
"""

from __future__ import annotations

import hashlib
import json
import os
import plistlib
import subprocess
import sys
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageChops, ImageDraw, ImageFont


def resolve_icon_style(icon_style: str = "auto") -> str:
    style = (icon_style or "auto").strip().lower()
    if style in ("macos", "linux", "windows"):
        return style
    if sys.platform == "darwin":
        return "macos"
    if sys.platform == "win32":
        return "windows"
    return "linux"


def _find_linux_icon_by_key(icon_key: str, png_index: dict[str, Path]) -> Path | None:
    if not icon_key:
        return None
    p = Path(icon_key)
    if p.is_absolute() and p.exists() and p.suffix.lower() in (".png", ".webp", ".jpg", ".jpeg", ".ico"):
        return p
    low = icon_key.lower()
    if low in png_index:
        return png_index[low]
    stem = Path(low).stem
    return png_index.get(stem)


def find_app_bundles() -> dict[str, Path]:
    """Return lowercase app name -> bundle, executable, shortcut, or PNG path."""
    found: dict[str, Path] = {}
    if sys.platform == "darwin":
        roots = [
            Path("/Applications"),
            Path.home() / "Applications",
            Path("/System/Applications"),
            Path("/System/Applications/Utilities"),
        ]
        for root in roots:
            if not root.exists():
                continue
            for pattern in ("*.app", "*/*.app"):
                for app_path in sorted(root.glob(pattern)):
                    if not app_path.is_dir():
                        continue
                    resolved = app_path.resolve()
                    names = {app_path.stem.lower(), resolved.stem.lower()}
                    plist_path = resolved / "Contents" / "Info.plist"
                    if plist_path.exists():
                        try:
                            with plist_path.open("rb") as fh:
                                pl = plistlib.load(fh)
                            for key in ("CFBundleDisplayName", "CFBundleName"):
                                val = pl.get(key)
                                if val:
                                    names.add(str(val).strip().lower())
                        except Exception:
                            pass
                    for n in names:
                        found.setdefault(n, resolved)

    elif sys.platform.startswith("linux"):
        home = Path.home()
        icon_dirs = [
            home / ".local/share/icons/Papirus/128x128/apps",
            Path("/usr/share/icons/Papirus/128x128/apps"),
            Path("/usr/share/icons/Papirus/64x64/apps"),
            Path("/usr/share/icons/hicolor/256x256/apps"),
            Path("/usr/share/icons/hicolor/128x128/apps"),
            Path("/usr/share/icons/hicolor/64x64/apps"),
            Path("/usr/share/icons/Adwaita/256x256/apps"),
            Path("/usr/share/icons/breeze/apps/64"),
            Path("/var/lib/flatpak/exports/share/icons/hicolor/128x128/apps"),
            home / ".local/share/flatpak/exports/share/icons/hicolor/128x128/apps",
            home / ".local/share/icons/hicolor/256x256/apps",
            home / ".local/share/icons/hicolor/128x128/apps",
            Path("/usr/share/pixmaps"),
        ]
        png_index: dict[str, Path] = {}
        for idir in icon_dirs:
            if not idir.exists():
                continue
            for png in sorted(idir.glob("*.png")):
                key = png.stem.lower()
                png_index.setdefault(key, png)
                found.setdefault(key, png)

        desktop_dirs = [
            Path("/usr/share/applications"),
            home / ".local/share/applications",
            Path("/var/lib/flatpak/exports/share/applications"),
            home / ".local/share/flatpak/exports/share/applications",
            Path("/var/lib/snapd/desktop/applications"),
        ]
        for ddir in desktop_dirs:
            if not ddir.exists():
                continue
            for df in sorted(ddir.glob("*.desktop")):
                try:
                    name_val = ""
                    icon_val = ""
                    for line in df.read_text(encoding="utf-8", errors="ignore").splitlines():
                        if line.startswith("Name=") and not name_val:
                            name_val = line.split("=", 1)[1].strip()
                        elif line.startswith("Icon=") and not icon_val:
                            icon_val = line.split("=", 1)[1].strip()
                    icon_path = _find_linux_icon_by_key(icon_val, png_index)
                    if icon_path and name_val:
                        found.setdefault(name_val.lower(), icon_path)
                except Exception:
                    continue

    elif sys.platform == "win32":
        start_dirs = [
            Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
            Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
        ]
        for sdir in start_dirs:
            if not sdir.exists():
                continue
            for lnk in sorted(sdir.rglob("*.lnk")):
                found.setdefault(lnk.stem.lower(), lnk)
        prog_dirs = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
        ]
        for pdir in prog_dirs:
            if not pdir.exists():
                continue
            for exe in sorted(pdir.glob("*/*.exe")):
                found.setdefault(exe.stem.lower(), exe)
    return found


def batch_extract_macos_icons(app_paths: dict[str, Path], cache_dir: Path, size: int = 256) -> dict[str, Path]:
    """Use built-in macOS JXA (AppKit NSWorkspace) to extract icons in one fast call."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Path] = {}
    to_extract: list[tuple[str, str, str]] = []

    for name, app_path in app_paths.items():
        resolved = app_path.resolve()
        slug = hashlib.sha1(f"macos:{resolved}:{size}".encode("utf-8")).hexdigest()[:16]
        out_png = cache_dir / f"{slug}.png"
        if out_png.exists() and out_png.stat().st_size > 200:
            result[name] = out_png
        else:
            to_extract.append((name, str(resolved), str(out_png)))

    if not to_extract or sys.platform != "darwin":
        return result

    jxa = """
    ObjC.import('AppKit');
    ObjC.import('Foundation');
    function run(argv) {
      var pairs = JSON.parse(argv[0]);
      var ws = $.NSWorkspace.sharedWorkspace;
      var sz = Number(argv[1]);
      for (var i = 0; i < pairs.length; i++) {
        try {
          var appPath = pairs[i][1];
          var outPath = pairs[i][2];
          var img = ws.iconForFile(appPath);
          if (!img) continue;
          var rect = $.NSMakeRect(0, 0, sz, sz);
          var rep = $.NSBitmapImageRep.alloc.initWithBitmapDataPlanesPixelsWidePixelsHighBitsPerSampleSamplesPerPixelHasAlphaIsPlanarColorSpaceNameBytesPerRowBitsPerPixel(
            null, sz, sz, 8, 4, true, false, $.NSCalibratedRGBColorSpace, 0, 0
          );
          $.NSGraphicsContext.saveGraphicsState;
          var ctx = $.NSGraphicsContext.graphicsContextWithBitmapImageRep(rep);
          $.NSGraphicsContext.setCurrentContext(ctx);
          img.drawInRectFromRectOperationFraction(rect, $.NSZeroRect, $.NSCompositingOperationSourceOver, 1.0);
          $.NSGraphicsContext.restoreGraphicsState;
          var png = rep.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $({}));
          png.writeToFileAtomically(outPath, true);
        } catch (e) {}
      }
    }
    """
    try:
        subprocess.run(
            ["osascript", "-l", "JavaScript", "-e", jxa, json.dumps(to_extract), str(size)],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=20,
        )
    except Exception:
        pass

    for name, _, out_str in to_extract:
        p = Path(out_str)
        if p.exists() and p.stat().st_size > 200:
            result[name] = p
    return result


def batch_extract_windows_icons(app_paths: dict[str, Path], cache_dir: Path) -> dict[str, Path]:
    """Use built-in Windows PowerShell (System.Drawing) to extract .exe and .lnk icons in one batch call."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Path] = {}
    to_extract: list[dict[str, str]] = []

    for name, app_path in app_paths.items():
        slug = hashlib.sha1(f"win:{app_path}".encode("utf-8")).hexdigest()[:16]
        out_png = cache_dir / f"{slug}.png"
        if out_png.exists() and out_png.stat().st_size > 200:
            result[name] = out_png
        else:
            to_extract.append({"name": name, "src": str(app_path), "dst": str(out_png)})

    if not to_extract or sys.platform != "win32":
        return result

    manifest = cache_dir / "_win_icon_jobs.json"
    manifest.write_text(json.dumps(to_extract), encoding="utf-8")
    ps = r"""
    param([string]$ManifestPath)
    Add-Type -AssemblyName System.Drawing
    $shell = New-Object -ComObject WScript.Shell
    $jobs = Get-Content -Raw -Path $ManifestPath | ConvertFrom-Json
    foreach ($j in $jobs) {
      try {
        $target = $j.src
        if ($target.ToLower().EndsWith('.lnk')) {
          $sc = $shell.CreateShortcut($target)
          if ($sc.IconLocation -and -not $sc.IconLocation.StartsWith(',')) {
            $cand = ($sc.IconLocation -split ',')[0]
            if (Test-Path $cand) { $target = $cand }
          } elseif ($sc.TargetPath -and (Test-Path $sc.TargetPath)) {
            $target = $sc.TargetPath
          }
        }
        $icon = [System.Drawing.Icon]::ExtractAssociatedIcon($target)
        if ($icon) {
          $bmp = $icon.ToBitmap()
          $bmp.Save($j.dst, [System.Drawing.Imaging.ImageFormat]::Png)
          $bmp.Dispose()
          $icon.Dispose()
        }
      } catch {}
    }
    """
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps, str(manifest)],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=25,
        )
    except Exception:
        pass
    finally:
        try:
            manifest.unlink(missing_ok=True)
        except Exception:
            pass

    for item in to_extract:
        p = Path(item["dst"])
        if p.exists() and p.stat().st_size > 200:
            result[item["name"]] = p
    return result


def make_rounded_mask(size: int, radius_ratio: float = 0.225) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    r = max(3, int(round(size * radius_ratio)))
    draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=r, fill=255)
    return mask


def _is_already_tiled(img: Image.Image) -> bool:
    """Return True if an icon already fills a rounded tile (like a macOS AppKit squircle)."""
    w, h = img.size
    px = img.load()
    # Sample mid-edges (top, bottom, left, right) and inner corners at 16% inset
    edge_pts = [(w // 2, 2), (w // 2, h - 3), (2, h // 2), (w - 3, h // 2)]
    inner_corners = [
        (int(w * 0.16), int(h * 0.16)),
        (int(w * 0.84), int(h * 0.16)),
        (int(w * 0.16), int(h * 0.84)),
        (int(w * 0.84), int(h * 0.84)),
    ]
    edge_hits = sum(1 for x, y in edge_pts if px[x, y][3] > 200)
    corner_hits = sum(1 for x, y in inner_corners if px[x, y][3] > 200)
    return edge_hits >= 3 and corner_hits >= 3


def _avg_luma_chroma(img: Image.Image) -> tuple[float, float]:
    small = img.resize((16, 16), Image.Resampling.BILINEAR)
    lumas = []
    chromas = []
    for (r, g, b, a) in small.getdata():
        if a > 120:
            lumas.append(0.299 * r + 0.587 * g + 0.114 * b)
            chromas.append(max(r, g, b) - min(r, g, b))
    if not lumas:
        return 128.0, 0.0
    return sum(lumas) / len(lumas), sum(chromas) / len(chromas)


def _avg_luma(img: Image.Image) -> float:
    return _avg_luma_chroma(img)[0]


def normalize_icon(
    img: Image.Image,
    target_size: int,
    dark_theme: bool = True,
    icon_style: str = "auto",
) -> Image.Image:
    """Trim transparent padding, apply OS-authentic framing, and keep dark icons legible."""
    style = resolve_icon_style(icon_style)
    rgba = img.convert("RGBA")
    alpha = rgba.split()[-1]
    bbox = alpha.getbbox()
    if bbox:
        rgba = rgba.crop(bbox)

    w, h = rgba.size
    side = max(w, h)
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(rgba, ((side - w) // 2, (side - h) // 2), rgba)
    resized = sq.resize((target_size, target_size), Image.Resampling.LANCZOS)

    px = resized.load()
    corners_opaque = sum(
        1
        for cx, cy in ((2, 2), (target_size - 3, 2), (2, target_size - 3), (target_size - 3, target_size - 3))
        if px[cx, cy][3] > 200
    )

    luma, chroma = _avg_luma_chroma(resized)
    is_dark_mono = luma < 46.0 and chroma < 24.0

    if style == "linux":
        # Freedesktop icons stay unboxed with natural silhouettes; only clip raw hard squares softly.
        if corners_opaque >= 3:
            mask = make_rounded_mask(target_size, radius_ratio=0.20)
            resized.putalpha(ImageChops.darker(resized.split()[-1], mask))
        elif dark_theme and is_dark_mono:
            # Give dark monochrome glyphs a warm light circular plate so they remain legible on dark surfaces.
            badge = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))
            bdraw = ImageDraw.Draw(badge)
            bdraw.ellipse(
                (0, 0, target_size - 1, target_size - 1),
                fill=(234, 229, 220, 255),
                outline=(239, 233, 222, 48),
                width=1,
            )
            pad = max(3, int(round(target_size * 0.17)))
            inner = resized.resize((target_size - 2 * pad, target_size - 2 * pad), Image.Resampling.LANCZOS)
            badge.paste(inner, (pad, pad), inner)
            return badge
        return resized

    if style == "windows":
        # Windows 11 Fluent geometry: crisp 14% rounded tile framing for free-form marks or sharp squares.
        radius_ratio = 0.14
        if corners_opaque >= 3:
            mask = make_rounded_mask(target_size, radius_ratio=radius_ratio)
            resized.putalpha(ImageChops.darker(resized.split()[-1], mask))
        elif not _is_already_tiled(resized):
            tile = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))
            tdraw = ImageDraw.Draw(tile)
            r = max(3, int(round(target_size * radius_ratio)))
            if dark_theme and is_dark_mono:
                fill = (234, 229, 220, 255)
                rim = (239, 233, 222, 48)
            else:
                fill = (36, 34, 31, 255) if dark_theme else (238, 233, 224, 255)
                rim = (239, 233, 222, 36) if dark_theme else (31, 27, 22, 28)
            tdraw.rounded_rectangle((0, 0, target_size - 1, target_size - 1), radius=r, fill=fill, outline=rim, width=1)
            pad = max(3, int(round(target_size * 0.16)))
            inner = resized.resize((target_size - 2 * pad, target_size - 2 * pad), Image.Resampling.LANCZOS)
            tile.paste(inner, (pad, pad), inner)
            return tile
        if dark_theme and luma < 52.0:
            overlay = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))
            odraw = ImageDraw.Draw(overlay)
            r = max(3, int(round(target_size * radius_ratio)))
            odraw.rounded_rectangle(
                (1, 1, target_size - 2, target_size - 2),
                radius=r,
                outline=(239, 233, 222, 42),
                width=1,
            )
            resized = Image.alpha_composite(resized, overlay)
        return resized

    # macOS squircle geometry (radius 22.5%): wrap non-tiled free-form marks into a uniform squircle plate.
    radius_ratio = 0.225
    if corners_opaque >= 3:
        mask = make_rounded_mask(target_size, radius_ratio=radius_ratio)
        resized.putalpha(ImageChops.darker(resized.split()[-1], mask))
    elif not _is_already_tiled(resized):
        tile = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))
        tdraw = ImageDraw.Draw(tile)
        r = max(4, int(round(target_size * radius_ratio)))
        if dark_theme and is_dark_mono:
            fill = (234, 229, 220, 255)
            rim = (239, 233, 222, 48)
        else:
            fill = (38, 36, 33, 255) if dark_theme else (243, 239, 231, 255)
            rim = (239, 233, 222, 32) if dark_theme else (31, 27, 22, 24)
        tdraw.rounded_rectangle((0, 0, target_size - 1, target_size - 1), radius=r, fill=fill, outline=rim, width=1)
        pad = max(3, int(round(target_size * 0.16)))
        inner = resized.resize((target_size - 2 * pad, target_size - 2 * pad), Image.Resampling.LANCZOS)
        tile.paste(inner, (pad, pad), inner)
        return tile

    if dark_theme and luma < 52.0:
        overlay = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)
        r = max(4, int(round(target_size * radius_ratio)))
        odraw.rounded_rectangle(
            (1, 1, target_size - 2, target_size - 2),
            radius=r,
            outline=(239, 233, 222, 42),
            width=1,
        )
        resized = Image.alpha_composite(resized, overlay)
    return resized


def render_monogram_icon(
    name: str,
    target_size: int,
    dark_theme: bool = True,
    font_path: str | None = None,
    icon_style: str = "auto",
) -> Image.Image:
    """Clean OS-matched typographic monogram fallback when an app icon is unavailable."""
    style = resolve_icon_style(icon_style)
    img = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    bg = (38, 36, 33, 255) if dark_theme else (235, 229, 219, 255)
    rim = (239, 233, 222, 36) if dark_theme else (31, 27, 22, 32)
    fg = (239, 233, 222, 235) if dark_theme else (31, 27, 22, 230)

    if style == "linux":
        draw.ellipse((0, 0, target_size - 1, target_size - 1), fill=bg, outline=rim, width=1)
    else:
        ratio = 0.14 if style == "windows" else 0.225
        r = max(3, int(round(target_size * ratio)))
        draw.rounded_rectangle((0, 0, target_size - 1, target_size - 1), radius=r, fill=bg, outline=rim, width=1)

    words = [w for w in name.replace("-", " ").split() if w]
    if len(words) >= 2:
        letters = (words[0][0] + words[1][0]).upper()
    elif words:
        letters = words[0][:2].upper()
    else:
        letters = "?"

    fsize = max(12, int(round(target_size * 0.42)))
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont = ImageFont.load_default()
    candidates = [
        font_path or "",
        "/System/Library/Fonts/SFNS.ttf",
        "/System/Library/Fonts/HelveticaNeue.ttc",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for cand in candidates:
        if cand and Path(cand).exists():
            try:
                font = ImageFont.truetype(cand, fsize)
                break
            except Exception:
                continue

    tb = draw.textbbox((0, 0), letters, font=font)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    draw.text(((target_size - tw) / 2 - tb[0], (target_size - th) / 2 - tb[1]), letters, font=font, fill=fg)
    return img


class IconResolver:
    def __init__(
        self,
        cache_dir: Path,
        dark_theme: bool = True,
        custom_paths: dict[str, str] | None = None,
        icon_style: str = "auto",
    ):
        self.cache_dir = cache_dir
        self.dark_theme = dark_theme
        self.icon_style = resolve_icon_style(icon_style)
        self.bundles = find_app_bundles()
        self.custom_paths = {k.lower(): Path(v) for k, v in (custom_paths or {}).items() if v}
        self._extracted: dict[str, Path] = {}
        self._memo: dict[tuple[str, int], Image.Image] = {}

    def prefetch(self, app_names: Iterable[str]) -> None:
        mac_batch: dict[str, Path] = {}
        win_batch: dict[str, Path] = {}
        for name in app_names:
            low = name.lower()
            if low in self._extracted:
                continue
            custom = self.custom_paths.get(low)
            if custom and custom.exists():
                sfx = custom.suffix.lower()
                if sfx == ".app":
                    mac_batch[low] = custom
                elif sfx in (".exe", ".lnk"):
                    win_batch[low] = custom
                else:
                    self._extracted[low] = custom
                continue
            bundle = self.bundles.get(low)
            if not bundle:
                for bkey, bpath in self.bundles.items():
                    if bkey.replace(" ", "") == low.replace(" ", ""):
                        bundle = bpath
                        break
            if bundle:
                sfx = bundle.suffix.lower()
                if sfx == ".app":
                    mac_batch[low] = bundle
                elif sfx in (".exe", ".lnk"):
                    win_batch[low] = bundle
                else:
                    self._extracted[low] = bundle
        if mac_batch:
            self._extracted.update(batch_extract_macos_icons(mac_batch, self.cache_dir, size=256))
        if win_batch:
            self._extracted.update(batch_extract_windows_icons(win_batch, self.cache_dir))

    def get(self, name: str, size: int) -> Image.Image:
        low = name.lower()
        key = (low, size)
        if key in self._memo:
            return self._memo[key]
        if low not in self._extracted:
            self.prefetch([name])
        p = self._extracted.get(low)
        if p and p.exists():
            try:
                with Image.open(p) as raw:
                    icon = normalize_icon(raw, size, dark_theme=self.dark_theme, icon_style=self.icon_style)
                self._memo[key] = icon
                return icon
            except Exception:
                pass
        icon = render_monogram_icon(name, size, dark_theme=self.dark_theme, icon_style=self.icon_style)
        self._memo[key] = icon
        return icon
