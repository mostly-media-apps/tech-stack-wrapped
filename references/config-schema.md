# `wrapped-config.json` Schema

After running `scripts/scan.py` and completing the 5-step interview, save the user's choices to `wrapped-config.json` and pass it to `scripts/render.py`.

Keeping the configuration in this file makes follow-up edits ("swap Postman for Docker", "switch to light mode", "change Gemini to 2 months") take seconds without re-running the interview.

## Top-level fields

| Field | Type | Description |
| --- | --- | --- |
| `title` | string | Hero title, e.g. `"2026"` or `"Last 30 days"` |
| `subtitle` | string | One-line subtitle under the hero title, e.g. `"Apps, AI models, and what changed this year"` |
| `machine` | string | Machine label shown above the title, e.g. `"MacBook Pro 16\""` |
| `date_range` | string | Overall span label, e.g. `"Jan 1 to Dec 31"` |
| `header_tag` | string | Running top-right label, e.g. `"2026 Tech Stack Wrapped"` |
| `theme` | `"dark"` \| `"light"` | Warm dark (`#12110f`) or warm editorial light (`#f7f4ee`) |
| `icon_style` | `"auto"` \| `"macos"` \| `"linux"` \| `"windows"` | Icon framing geometry: macOS squircle, Linux unboxed Freedesktop, or Windows 11 Fluent tile (default `"auto"`) |
| `credit` | string \| `""` | Optional quiet footer credit on the summary card / end frame (set `""` to hide) |
| `formats` | list of strings | Any combination of `["mp4", "png", "gif"]` |
| `output_dir` | string | Folder for rendered outputs (default `"output"`) |
| `output_basename` | string | Base filename without extension (default `"tech-stack-wrapped"`) |
| `apps` | object \| `null` | Omit or set `null` to skip the Apps chapter cleanly |
| `models` | object \| `null` | Omit or set `null` to skip the Models chapter cleanly |
| `spend` | object \| `null` | Omit or set `null` to skip the Paid vs API Cost chapter |
| `showcase` | object \| `null` | Omit or set `null` to skip the Utilities, new & rising chapter |
| `icon_overrides` | object | Optional `{ "App Name": "/path/to/App.app or icon.png" }` |

## Chapter objects

### `apps`
Supports `"unit": "hours"` (default, for Screen Time, Windows UserAssist, or ActivityWatch), `"days"` (for macOS Spotlight or Linux recent activity), or `"launches"`.
```json
{
  "unit": "hours",
  "subtitle": "Active non-game time",
  "date_range": "Jan 1 to Dec 31, 2026",
  "total_hours": 1104.0,
  "total_apps": 68,
  "footnote": "Excludes games & OS helpers",
  "items": [
    { "name": "VS Code", "hours": 312.4 }
  ]
}
```

### `models`
```json
{
  "subtitle": "Local AI sessions",
  "date_range": "Jan 1 to Dec 31, 2026",
  "total_tokens": 4820000000,
  "total_models": 9,
  "items": [
    { "name": "Claude Sonnet 5.5", "provider": "Anthropic", "tokens": 2180000000 }
  ]
}
```

### `spend`
```json
{
  "period_label": "in 2026",
  "footnote": "4.82B tokens · local logs",
  "providers": [
    {
      "name": "Claude",
      "provider": "Anthropic",
      "plan": "Team Standard · 12 mo",
      "paid_usd": 360,
      "api_usd": 1940,
      "estimated": false
    }
  ]
}
```

### `showcase`
Apps listed here should not repeat apps already shown in `apps.items`.
```json
{
  "title": "Utilities, new & rising",
  "count_note": "18 apps beyond your top 10",
  "utilities_header_note": "5 tools · 4 open source",
  "utilities": [
    { "name": "Docker", "role": "Local containers", "open_source": false }
  ],
  "new_apps_note": "3 additions · Q4",
  "new_apps": [
    { "name": "LocalSend", "date": "Oct 4", "role": "Local LAN file sharing", "meta": "open source" }
  ],
  "rising_note": "2 heading into 2027",
  "rising": [
    { "name": "Neovim", "role": "Modal code editor", "stat": "Daily driver", "date": "Dec", "accent": true }
  ]
}
```
