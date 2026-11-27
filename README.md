# Personal Coach App

A local-only web app that acts as my training coach. It pulls my Garmin data (official Personal API), lets me log lifts and bodyweight, shows it all on a dashboard, and uses the Claude Code CLI (`claude -p`) to review my week and write next week's plan.

Single user, runs on my Windows PC, not deployed anywhere.

## Status

Early setup. See [CLAUDE.md](CLAUDE.md) for the full spec and build order.

## Tech

- Python 3.12+, FastAPI, SQLite
- Plain HTML/CSS/JS + Chart.js (no build step)
- `uv` for packages
- Coach runs through the Claude Code CLI in headless mode (Pro plan, no API credits)

## Setup (Windows, PowerShell)

> Run instructions will be filled in as milestones land.

```powershell
git clone https://github.com/Oded-1/personal-coach-app.git
cd personal-coach-app
copy .env.example .env   # then fill in your Garmin API key
```

## Privacy

`.env` (secrets) and the SQLite database (personal health data) are gitignored and never committed.
