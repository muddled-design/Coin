# Coin — Atlantis journal

Append one dated line per meaningful unit of work. Archon's daily sync ingests new entries. Format: `- YYYY-MM-DD — what changed`.

- 2026-08-26 — Found dormant since 2026-04-13 (a 2026-07-30 checkpoint commit had shipped real functionality nobody had run since); revived with a manual health-check run against live data. Both AI keys (Anthropic, OpenAI) were out of credits — replaced `ai/analyzer.py`'s SDK calls with `claude -p` (Claude subscription login, no metered credits), same mechanism as `infrastructure/jarvis/ask.sh`. Migrated off Mr. Wick's Mac onto the VPS (`13.140.144.195`): headless scheduler + dashboard as systemd services, `coin-pull.timer` auto-deploys. Dropped the rumps menubar/macOS notifications (no GUI on a headless box) in favor of Telegram alerts via the existing Archon bot.

