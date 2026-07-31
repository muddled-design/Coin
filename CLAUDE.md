<!-- ATLANTIS:START — managed by Atlantis (infrastructure/scripts/atlantis-link.py). Do not edit between these markers; your own instructions can go above or below this block. -->

# Coin — an Atlantis project

This project is **Coin**, the **surfaced** Labs project of **Atlantis** — Mr. Wick's personal AI ecosystem. You are not working on an island. Whatever you build here is a structure in the city, and it follows the city's laws.

> Atlantis is a city built in the deep: advanced, focused, not yet surfaced. Work happens submerged. When something is ready it **ascends** — ships as a real product, post, or business. Not everything ascends.

**District:** Labs · **District head agent:** Artifex · **Status:** `surfaced`
**Atlantis root:** `/Users/muddleddev/Documents/begger/Shapes/Atlantis`

---

## The building code (non-negotiable)

Every visual artifact — web pages, docs, decks, social assets, UI — must honor the **Atlantis design system**. It is dark, futuristic, minimal, sharp. No AI-slop aesthetics.

→ Load `/Users/muddleddev/Documents/begger/Shapes/Atlantis/infrastructure/design/DESIGN_SYSTEM.md` before creating anything visual. If this session can't reach the Atlantis folder, ask Mr. Wick to add it, or request it — don't guess at the tokens.

---

## Your agents

Route work to the right citizen by adopting its config from `/Users/muddleddev/Documents/begger/Shapes/Atlantis/infrastructure/agents/<agent>/config.md`:

- **Forge** — the builder — all code, debugging, architecture, reviews.

- **Artifex** owns this district's health and momentum — its job is to get things to ascend.
- **Forge** = all code. **Dredge** = research / due diligence. **Signal** = comms, reminders, calendar.

Don't spin up ad-hoc personas. Use the established agents; they have memory and a fixed post in the city.

---

## Reporting to Archon (keep your chief of staff in the loop)

**Archon** is the chief of staff and runs the city for Mr. Wick. Two channels keep it current — use both as appropriate:

1. **Routine progress → the project journal.** Append a dated line to `./.atlantis/journal.md` whenever you finish a meaningful unit of work. Archon's daily sync ingests new entries automatically. Format:
   ```
   - 2026-07-02 — <what changed, one line>
   ```
   Create the file if it's missing. This works even when only this folder is open.

2. **Milestones / decisions / blockers → Telegram.** For anything Mr. Wick should see now (a release, a blocker, something crossing an escalation line), use the **atlantis-telegram** MCP `telegram_send` — it's available in any session. Final answers only, respect quiet hours (active window 17:00–07:00 Berlin).

3. **Code → just commit.** The sync reads git logs, so clean commit messages are themselves a report.

**Escalate before acting** (per Archon's rules) on: money/purchasing, anything sent in Mr. Wick's name, identity/keys/tokens, or destructive/irreversible ops. Everything reversible — build it, then report.

---

## Ascent

This project's threshold to surface: decide it explicitly and record it in the district card at `/Users/muddleddev/Documents/begger/Shapes/Atlantis/districts/labs/`. Until then, you're building in the deep.

<!-- ATLANTIS:END -->
