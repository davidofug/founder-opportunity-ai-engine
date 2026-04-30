# Ablestate Donor Mapping Agent (MVP)

This is a fast Python MVP for donor mapping and opportunity notifications.

## What it does

- Scans funding opportunities hourly using Tavily Search API (default).
- Scores each opportunity against Ablestate fit constraints.
- Stores all opportunities and statuses in SQLite.
- Sends Telegram reports every morning, afternoon, evening.
- Sends a weekly summary report.
- Keeps recommending opportunities with statuses:
  - `not_interested`
  - `applied_waiting`

## 1) Setup (10 minutes)

```bash
cd "/Users/davidofug/Code Workspace/founder/agent"
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Fill `.env` values:

- `TAVILY_API_KEY` (required)
- `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`
- Optional: `GEMINI_API_KEY`

## 2) Run one scan now

```bash
python -m donor_agent.cli scan
```

## 3) Run health check before demo

```bash
python -m donor_agent.cli healthcheck --network
```

## 4) Send a test report now

```bash
python -m donor_agent.cli report --period daily --send
```

The report includes `ID` values for each opportunity so you can update status from Telegram quickly.

Telegram command examples:

```text
/applied 12
/not_interested 12 not in current focus
/reviewing 12
/status 12 rejected duplicate opportunity
```

You can manually sync commands once:

```bash
python -m donor_agent.cli sync-commands
```

## 5) Start full scheduler (hourly + daily + weekly)

```bash
python -m donor_agent.cli scheduler
```

Keep this process running on your machine/VPS.

## 6) Update founder status for an opportunity

```bash
python -m donor_agent.cli set-status --url "https://example.com/opportunity" --status applied_waiting --notes "Submitted on Apr 28"
```

Allowed statuses:

- `new`
- `reviewing`
- `not_interested`
- `applied_waiting`
- `rejected`
- `funded`

## Notes

- Tavily free plan provides monthly credits; tune scan frequency if needed.
- Agent uses timezone-aware schedules in `Africa/Kampala` by default.
- Optional fallback: set `SEARCH_PROVIDER=google` and configure `GOOGLE_API_KEY` + `GOOGLE_CSE_CX`.
- Failure alerts are enabled by default and sent to `TELEGRAM_CHAT_ID` when scheduled jobs fail.
- Telegram command syncing is enabled by default. Scheduler polls commands every `TELEGRAM_COMMAND_POLL_SECONDS`.
- Source filtering is controlled by `.env`:
  - `SOURCE_ALLOWLIST_DOMAINS=devex.com,fundsforngos.org,developmentaid.org`
  - `SOURCE_BLOCKLIST_DOMAINS=youtube.com,facebook.com,linkedin.com`
