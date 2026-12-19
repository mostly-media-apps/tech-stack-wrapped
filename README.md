<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/banner-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="assets/banner-light.png" />
  <img src="assets/banner-dark.png" alt="Tech Stack Wrapped — Turn local app and AI logs into a 1080p Year-in-Review video and summary card" width="100%" />
</picture>

<br /><br />

<a href="https://github.com/mostly-media-apps/tech-stack-wrapped/stargazers"><img src="https://img.shields.io/github/stars/mostly-media-apps/tech-stack-wrapped?style=flat-square&label=Stars&color=ea7e47&labelColor=1c1a18" alt="GitHub Stars" /></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-4cc38a?style=flat-square&labelColor=1c1a18" alt="MIT License" /></a>
<img src="https://img.shields.io/badge/Platform-macOS%20%C2%B7%20Linux%20%C2%B7%20Windows-5c93d9?style=flat-square&labelColor=1c1a18" alt="macOS, Linux, Windows" />
<img src="https://img.shields.io/badge/Privacy-100%25%20Local-4cc38a?style=flat-square&labelColor=1c1a18" alt="100% Local" />
<img src="https://img.shields.io/badge/Output-1080p%20MP4%20%C2%B7%20GIF%20%C2%B7%20PNG-d6b062?style=flat-square&labelColor=1c1a18" alt="1080p MP4, GIF, PNG" />
<img src="https://img.shields.io/badge/Python-3.9%2B-8a847a?style=flat-square&labelColor=1c1a18" alt="Python 3.9+" />

<br />

<img src="https://img.shields.io/badge/Reads%20logs%20from-Claude%20Code-1c1a18?style=flat-square&labelColor=262421" alt="Claude Code" />
<img src="https://img.shields.io/badge/Codex%20CLI-1c1a18?style=flat-square" alt="Codex CLI" />
<img src="https://img.shields.io/badge/OpenCode-1c1a18?style=flat-square" alt="OpenCode" />
<img src="https://img.shields.io/badge/Grok%20Build-1c1a18?style=flat-square" alt="Grok Build" />
<img src="https://img.shields.io/badge/Built--in%20OS%20Usage%20%C2%B7%20ActivityWatch-1c1a18?style=flat-square" alt="Built-in OS usage and ActivityWatch" />

<br />

[Quick start](#quick-start) · [OS variations](#macos-linux--windows) · [How it works](#how-it-works) · [Four chapters](#four-chapters) · [Themes](#themes) · [What it reads](#what-it-reads)

<br />

<img src="assets/demo.gif" alt="Tech Stack Wrapped animated 4-chapter preview" width="880" />

</div>

<br />

Tech Stack Wrapped is an Agent Skill that turns your local app-usage and AI CLI logs into a 1080p year-in-review video and a PNG summary card. The video covers your most used apps and models, what you paid for AI subscriptions compared with API list prices, and the utilities you installed or used more during the period.

<table>
  <tr>
    <td width="25%" valign="top">
      <strong>5-step chat interview</strong><br />
      <sub>Scans local logs first, then asks only for what isn't on disk. You don't write a config file or pass CLI flags.</sub>
    </td>
    <td width="25%" valign="top">
      <strong>Native OS icons</strong><br />
      <sub>Apple squircles on macOS, unboxed Freedesktop icons on Linux, Fluent tiles on Windows.</sub>
    </td>
    <td width="25%" valign="top">
      <strong>Local & read-only scripts</strong><br />
      <sub>Scanner and renderer make zero network calls and never extract prompt text or source code.</sub>
    </td>
    <td width="25%" valign="top">
      <strong>Full year or 30-day mode</strong><br />
      <sub>Run it once for all of 2026, or on a rolling window (<code>30d</code>, <code>90d</code>) to track subscription ROI through the year.</sub>
    </td>
  </tr>
</table>

---

## Quick start

Install as an Agent Skill in Claude Code, Codex, OpenCode, or Cursor:

```bash
npx skills add mostly-media-apps/tech-stack-wrapped
```

Open a new chat and ask:

```text
Make my 2026 Tech Stack Wrapped
```

To use it without installing the skill, clone the repo:

```bash
git clone https://github.com/mostly-media-apps/tech-stack-wrapped.git
```

Then paste this line into a new agent chat:

```text
Read ./tech-stack-wrapped/SKILL.md and walk me through building my 2026 Tech Stack Wrapped.
```

> [!TIP]
> For the last 30 days instead of a full year, ask for `"my last 30 days Tech Stack Wrapped"` or pass `--period 30d` to `scripts/scan.py`.

---

## macOS, Linux & Windows

Tech Stack Wrapped detects your operating system and adjusts icon extraction, icon framing (`icon_style`), fonts, and log paths to match. On dark themes, dark monochrome icons get a warm backing plate so they stay legible.

<table>
  <tr>
    <td width="33%" valign="top">
      <img src="assets/preview-card.png" alt="macOS Tech Stack Wrapped summary card" />
      <br />
      <strong>macOS</strong> · <a href="examples/sample-config.json">sample config</a><br />
      <sub>Native <code>.app</code> icons extracted via AppKit, framed in Apple squircles.</sub>
    </td>
    <td width="33%" valign="top">
      <img src="assets/os-linux.png" alt="Linux Tech Stack Wrapped summary card" />
      <br />
      <strong>Linux</strong> · <a href="examples/sample-linux.json">sample config</a><br />
      <sub><code>.desktop</code> icons from Papirus, hicolor, or Flatpak/Snap, shown unboxed.</sub>
    </td>
    <td width="33%" valign="top">
      <img src="assets/os-windows.png" alt="Windows Tech Stack Wrapped summary card" />
      <br />
      <strong>Windows</strong> · <a href="examples/sample-windows.json">sample config</a><br />
      <sub>Native <code>.exe</code> and Start Menu <code>.lnk</code> icons, framed in Windows 11 Fluent tiles.</sub>
    </td>
  </tr>
</table>

<details>
<summary><strong>Compare full 9-app icon columns by OS</strong></summary>

<br />

<table>
  <tr>
    <td width="33%">
      <img src="assets/slide-apps.png" alt="macOS Apps chapter with Apple squircle icons" />
      <br />
      <strong>macOS</strong> · <code>icon_style: "macos"</code>
    </td>
    <td width="33%">
      <img src="assets/os-linux-apps.png" alt="Linux Apps chapter with unboxed Freedesktop icons" />
      <br />
      <strong>Linux</strong> · <code>icon_style: "linux"</code>
    </td>
    <td width="33%">
      <img src="assets/os-windows-apps.png" alt="Windows Apps chapter with Fluent rounded tiles" />
      <br />
      <strong>Windows</strong> · <code>icon_style: "windows"</code>
    </td>
  </tr>
</table>

</details>

### Platform support matrix

| Capability | macOS | Linux | Windows |
| --- | :---: | :---: | :---: |
| **Claude Code, Codex CLI, OpenCode, Grok logs** | ✓ | ✓ | ✓ |
| **Native app icon extraction** | ✓ *(AppKit `.app`)* | ✓ *(`.desktop` + themes)* | ✓ *(PowerShell `.exe` / `.lnk`)* |
| **OS-matched icon framing (`icon_style`)** | ✓ *(Squircle)* | ✓ *(Unboxed)* | ✓ *(Fluent tile)* |
| **Built-in OS app usage (zero install)** | ✓ *(Screen Time / Spotlight)* | ✓ *(Recent activity)* | ✓ *(UserAssist focus hours)* |
| **Optional ActivityWatch hours** | ✓ | ✓ | ✓ |
| **1080p MP4, GIF & 1600x900 PNG card** | ✓ | ✓ | ✓ |

---

## How it works

```mermaid
flowchart LR
  A["Local logs (Apps + AI CLIs)"] --> B["Read-only scanner (scan.py)"]
  B --> C["5-step interview (SKILL.md)"]
  C --> D["OS icon extractor (icons.py)"]
  D --> E["Editorial renderer (render.py)"]
  E --> F["1080p MP4, GIF & PNG card"]
```

The skill scans your local logs first and shows you what it found. It then asks only about what it can't detect on its own, such as which plans you paid for and which apps to leave out. An example session:

```text
Agent   Scanned local logs (metadata only, nothing uploaded):
        · Apps: 1,104.0h active across 68 apps (Jan 1 to Dec 31)
        · AI:   4.82B tokens across 9 models (~$3,180 API list value)

        1. Scope & format? [default: 2026, dark theme, 1080p MP4 + PNG card]
You     defaults

Agent   2. Top 10 apps ready (pre-flagged games excluded). Hide anything else?
You     drop Spotify

Agent   3. Which plans did you pay for?
        Detected: Claude ($1,940 API), ChatGPT ($860), Gemini ($380)
You     Claude Team Standard 12 mo, ChatGPT Plus 12 mo, Gemini AI Pro 3 mo

Agent   4. Here are 10 utilities and recent installs beyond your Top 10. Keep or swap?
You     keep them

Agent   Saved wrapped-config.json and rendered:
        · output/2026-wrapped.mp4       (27.8s, 1080p H.264)
        · output/2026-wrapped-card.png  (1600x900 summary card)
```

Your answers are saved to `wrapped-config.json`, which stays local and is git-ignored. To change something afterwards, ask in the same chat, for example `"switch to light mode"`, `"swap Postman for Docker"`, or `"change Gemini to 2 months"`. The skill updates the JSON file and re-renders without repeating the interview.

---

## Four chapters

Each chapter renders at `1920x1080` and `30 fps`, with fixed-width (tabular) numbers, no boxed cards, and OS-matched app icons. A chapter is skipped when its data source is missing or you leave it out, and the remaining chapters are renumbered. For example, with only AI Models and Spend, they read `01 / 02` and `02 / 02`.

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="assets/slide-apps.png" alt="01 Most used apps" />
      <br />
      <strong>01 · Most used apps</strong><br />
      <sub>Active hours (or active days via Spotlight and Linux recent activity), with games and OS helpers filtered out.</sub>
    </td>
    <td width="50%" valign="top">
      <img src="assets/slide-models.png" alt="02 Most used models" />
      <br />
      <strong>02 · Most used models</strong><br />
      <sub>Token totals from local Claude Code, Codex CLI, OpenCode, and Grok Build logs.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="assets/slide-spend.png" alt="03 Paid vs API cost" />
      <br />
      <strong>03 · Paid vs API cost</strong><br />
      <sub>What you paid for subscriptions compared with the same usage at API list prices.</sub>
    </td>
    <td width="50%" valign="top">
      <img src="assets/slide-utilities.png" alt="04 Utilities, new and rising" />
      <br />
      <strong>04 · Utilities, new & rising</strong><br />
      <sub>Utilities, recent installs, and rising tools, none repeated from the Top 10.</sub>
    </td>
  </tr>
</table>

---

## Themes

Choose `"theme": "dark"` or `"theme": "light"` during the interview, or switch at any time afterwards. Every run can also export a `1600x900` PNG summary card to share on X, LinkedIn, or your GitHub profile. The card doesn't need `ffmpeg`.

<table>
  <tr>
    <td width="50%">
      <img src="assets/preview-card.png" alt="Warm dark summary card" />
      <br />
      <strong>Warm dark</strong> · <code>#12110f</code>
    </td>
    <td width="50%">
      <img src="assets/preview-card-light.png" alt="Warm paper summary card" />
      <br />
      <strong>Warm paper</strong> · <code>#f7f4ee</code>
    </td>
  </tr>
</table>

---

## What it reads

> [!NOTE]
> The scanner and renderer scripts run locally with zero network calls. They open databases read-only and extract only token counts, model IDs, timestamps, and app focus totals, never prompt text, source code, or API keys. When you run the skill through an agent that uses a cloud model, that model provider sees these aggregate counts. To keep them on your machine, run the scripts yourself with the [manual CLI](#manual-cli--details).

| Source | Path checked | Used for |
| --- | --- | --- |
| **Claude Code** | `~/.claude/projects/**/*.jsonl` (plus `~/.claude-*` profiles) | Model tokens & API list cost |
| **Codex CLI** | `~/.codex/sessions/**/*.jsonl` | Model tokens & API list cost |
| **OpenCode** | `~/.local/share/opencode/opencode.db` or `%LOCALAPPDATA%\opencode\opencode.db` | Model tokens & API list cost |
| **Grok Build** | `~/.grok/sessions/**/usage.json` | Model tokens & exact xAI cost |
| **macOS Screen Time** *(built-in)* | `~/Library/Application Support/Knowledge/knowledgeC.db` | Exact active app hours (needs Full Disk Access) |
| **macOS Spotlight** *(built-in)* | `/Applications` & `/System/Applications` (`mdls`) | Zero-permission fallback: active days & launch counts |
| **Windows UserAssist** *(built-in)* | `HKCU\...\Explorer\UserAssist\...\Count` | Cumulative foreground app focus hours (zero install, no admin) |
| **Linux Recent Activity** *(built-in)* | `~/.local/share/recently-used.xbel` | Zero-install fallback: active days per desktop app |
| **ActivityWatch** *(optional)* | Standard macOS, Linux, or Windows `peewee-sqlite.v2.db` | Exact cross-platform active app hours |
| **Installed apps** | `/Applications`, Linux `.desktop` + icon themes, Windows Start Menu + `Program Files` | Native OS icons and install dates |

---

## Manual CLI & details

<details>
<summary><strong>Run without an AI agent</strong></summary>

<br />

Scan a calendar year, a rolling window (`30d`, `90d`), or a custom range (`YYYY-MM-DD..YYYY-MM-DD`):

```bash
python3 scripts/scan.py --period 2026 --out wrapped-scan.json
python3 scripts/scan.py --period 30d --out wrapped-scan-30d.json
```

Render any of the bundled OS sample configs, or write your own `wrapped-config.json` following [`references/config-schema.md`](references/config-schema.md):

```bash
python3 scripts/render.py --config examples/sample-config.json
python3 scripts/render.py --config examples/sample-linux.json
python3 scripts/render.py --config examples/sample-windows.json
```

</details>

<details>
<summary><strong>Requirements</strong></summary>

<br />

- **OS:** macOS, Linux, or Windows. macOS extracts native `.app` icons via AppKit. Linux resolves `.desktop` `Icon=` entries across system themes (Papirus, Adwaita, Breeze, hicolor, pixmaps) plus Flatpak and Snap exports. Windows extracts `.exe` and Start Menu `.lnk` icons via built-in PowerShell. Missing icons fall back to OS-matched monogram tiles or custom `icon_overrides`.
- **Python 3.9+** and **Pillow** (`pip install pillow`).
- **ffmpeg** (`brew install ffmpeg`, `apt install ffmpeg`, or `winget install Gyan.FFmpeg`) for MP4 and GIF output. Without `ffmpeg`, `render.py` still builds the `1600x900` PNG summary card.

</details>

<details>
<summary><strong>Limitations & pricing overrides</strong></summary>

<br />

- **Browser chats have no local logs.** Claude.ai, ChatGPT web, Gemini web, and Grok web do not write token logs to disk, so local totals cover only CLI and desktop agent sessions.
- **macOS Screen Time needs Full Disk Access.** Without it, `scan.py` falls back to built-in Spotlight metadata (`active days`), so the Apps chapter still renders without a third-party tracker.
- **Windows UserAssist is cumulative.** Windows stores foreground focus hours in the Registry as running totals with no per-day breakdown, so `scan.py` labels UserAssist totals as cumulative (even on `30d` or `90d` windows) unless ActivityWatch is installed.
- **Model rates are kept in one file.** Edit [`references/pricing.json`](references/pricing.json) to check or override any model's public API rates or subscription presets.

</details>

---

<div align="center">
  <sub>MIT License · Built by <a href="https://github.com/mostly-media-apps">Mostly Media Apps</a> · <a href="https://github.com/mostly-media-apps/tech-stack-wrapped/issues">Report an issue</a></sub>
</div>
