---
name: tech-stack-wrapped
description: Generate a personal 1080p Tech Stack Wrapped video, GIF, and PNG summary card from local usage logs through a quick guided interview. Use when the user asks for their Tech Stack Wrapped, AI Wrapped, Mac Wrapped, coding year in review, monthly AI spend vs API value report, or pastes this skill into a new chat.
license: MIT
---

# Tech Stack Wrapped

Build a personal, 100% local **Tech Stack Wrapped** video (`1080p MP4`), optional `GIF`, and shareable `PNG` summary card from logs already on the user's machine (macOS, Linux, or Windows).

The skill runs as a short **guided interview**: scan first, show what exists, and ask only what the machine cannot know.

## Rules

- **Local and read-only:** Extract only aggregate usage metadata (token counts, model IDs, timestamps, app focus totals, and `/Applications` metadata). Never store or transmit chat prompt text, code, or credentials, and never upload anything.
- **No invented numbers:** Every app duration, token total, install date, and cost figure must come from `wrapped-scan.json` or explicitly from the user during the interview.
- **Graceful skips:** If a data source is missing (for example, no readable app-time tracker), omit that chapter cleanly. The renderer renumbers chapters automatically (`01 / 02`, `01 / 03`, etc.).
- **Zero duplicates:** Never repeat apps from **Most used apps** inside **Utilities, new & rising**.
- **Keep it fast:** Present smart defaults at every step so the user can reply with "looks good" or tweak just one or two items.

## Dependencies

Check once before rendering:
- `python3` (3.9+) and `Pillow` (`python3 -c "import PIL"` — install with `pip3 install pillow` if missing).
- `ffmpeg` for MP4/GIF (`which ffmpeg` — optional; without it, `render.py` still outputs the PNG summary card and prints the `brew install ffmpeg` command).

## Workflow

### Step 0: Privacy notice and local scan

Tell the user in one line which local log paths you are about to scan (metadata only, nothing leaves the machine), then run:

```bash
python3 <skill-dir>/scripts/scan.py --period 2026 --out wrapped-scan.json
```

If the user asked for a different window (such as last 30 days, 2025, or a date range), pass `--period 30d`, `--period 2025`, or `--period YYYY-MM-DD..YYYY-MM-DD`. If the user mentions extra Claude profiles (like `~/.claude-work`), pass `--extra-claude-dir ~/.claude-work` (note that `scan.py` auto-detects `~/.claude-*` folders automatically).

Read `wrapped-scan.json` (or the printed scan summary) before starting the interview.

### Step 1: Show findings + ask Scope & Format

Share a brief summary of what the scan found (date span, app usage source and unit — hours or active days, total AI tokens, estimated API list cost, and any missing sources). Then ask:

1. **Period & title:** Confirm the timeframe (default from scan, e.g., `2026` or `Last 30 days`).
2. **Theme:** `dark` (warm dark editorial, default) or `light` (warm paper).
3. **Output formats:** `mp4 + png` (default), `png` only, or `mp4 + png + gif`.
4. **Footer credit:** Include the quiet repo link (`github.com/mostly-media-apps/tech-stack-wrapped`) or keep it blank?

Wait for the user's reply. If they say "use defaults" or "ship it with defaults", apply the defaults and continue cleanly.

### Step 2: Top Apps cleanup (skip automatically if `apps` is null)

Show the top 12 non-game apps from `wrapped-scan.json` (noting whether the metric is `hours` from macOS Screen Time / Windows UserAssist / ActivityWatch, or `days` from built-in macOS Spotlight / Linux recent activity) plus any pre-flagged games that were already excluded. Ask:
- Any additional games, browsers, or private/work apps to remove from the Top 10?
- Any app names to tidy up (for example, `Visual Studio Code` -> `VS Code`)?
- If the fallback returned active days on macOS (`macOS Spotlight`), note in one line that granting Full Disk Access to the terminal gives exact built-in Screen Time hours if they prefer hours over active days.

### Step 3: Subscriptions paid vs. API value

List each detected AI provider from `wrapped-scan.json` alongside its local API list equivalent, and reference common monthly plan tiers from `<skill-dir>/references/pricing.json` (`common_plans`). Ask:
- Which subscriptions did you pay for and for how many months? (For example: "Claude Max 5x for 10 months, ChatGPT Plus for 12 months, Gemini Ultra for 1 month.")
- Any other subscriptions not logged locally that you want included, or should we skip the **Paid vs API cost** slide?

Calculate each provider's `paid_usd` transparently and show the implied multiplier (`API equiv / Paid`). If the user enters an estimated total for web or multi-surface usage not logged locally, mark `"estimated": true` on that provider row.

### Step 4: Utilities, new apps & rising stars (optional)

From `candidates.menubar_utilities` and `candidates.recent_installs` in `wrapped-scan.json` (excluding every app already in Step 2's Top 10!), draft a clean candidate lineup across three shelves:
- **Menubar & utilities** (up to 10 tools, noting open-source ones)
- **New apps** (up to 5 recent installs with install dates)
- **Rising stars** (up to 3 breakout tools heading into next year)

Show the draft as a short scannable list and ask:
- Keep this lineup, swap any apps in or out, or skip this slide?

### Step 5: Write config, render, then inspect visually

1. Write `wrapped-config.json` following `<skill-dir>/references/config-schema.md`.
2. Render the outputs and steady-state preview frames:

```bash
python3 <skill-dir>/scripts/render.py --config wrapped-config.json --preview-frames
```

3. **Visual check:** Inspect `output/<basename>-card.png` and the steady-state PNGs in `output/frames/`. Check for:
   - Truncated or colliding labels
   - Missing icons (fix with `icon_overrides` in `wrapped-config.json` if an installed app used an unexpected bundle name)
   - Accurate numbers and chapter counts (`01 / N`)
   Fix any visual issue and re-render once before showing the result.

4. Hand over the output file paths (`MP4`, `PNG` card, and `GIF` if requested) with a brief summary of the numbers and any data gaps (such as missing months or unlogged web chats).

## Fast edit loop after delivery

Keep `wrapped-config.json` in place. When the user asks for changes ("remove Steam", "swap Postman for Docker", "try light mode", "change Claude to $100/mo"), update only the relevant fields in `wrapped-config.json` and re-run `scripts/render.py --config wrapped-config.json` without repeating the interview.
