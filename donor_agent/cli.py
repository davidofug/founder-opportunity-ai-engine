from __future__ import annotations

import argparse
import logging
import sys

from donor_agent.config import load_settings
from donor_agent.db import connect
from donor_agent.health import format_healthcheck_report, run_healthcheck
from donor_agent.runner import (
    quick_recent_snapshot,
    run_report,
    run_scan,
    update_opportunity_status,
)
from donor_agent.scheduler import start_scheduler
from donor_agent.telegram_commands import sync_telegram_commands


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ablestate donor mapping agent")
    parser.add_argument("--env-file", default=None, help="Path to .env file")

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("scan", help="Run one discovery + scoring scan")

    report = sub.add_parser("report", help="Generate report")
    report.add_argument("--period", default="daily", choices=["daily", "morning", "afternoon", "evening", "weekly"])
    report.add_argument("--send", action="store_true", help="Send to Telegram")

    scheduler = sub.add_parser("scheduler", help="Run continuous scheduler")
    scheduler.add_argument("--debug", action="store_true", help="Enable debug logs")

    status = sub.add_parser("set-status", help="Set opportunity status")
    status.add_argument("--url", required=True)
    status.add_argument(
        "--status",
        required=True,
        choices=["new", "reviewing", "not_interested", "applied_waiting", "rejected", "funded"],
    )
    status.add_argument("--notes", default="")

    recent = sub.add_parser("recent", help="Show recent opportunities")
    recent.add_argument("--hours", type=int, default=48)

    health = sub.add_parser("healthcheck", help="Validate configuration and connectivity")
    health.add_argument(
        "--network",
        action="store_true",
        help="Also test live API connectivity (Tavily/Google + Telegram getMe/getChat)",
    )

    sub.add_parser("sync-commands", help="Pull Telegram bot commands and apply status updates")

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    settings = load_settings(args.env_file)

    if args.command == "scheduler" and args.debug:
        logging.getLogger().setLevel(logging.DEBUG)

    try:
        if args.command == "scheduler":
            start_scheduler(settings)
            return

        if args.command == "healthcheck":
            results = run_healthcheck(settings, network=args.network)
            report = format_healthcheck_report(results)
            print(report)
            if any(not r.ok for r in results):
                sys.exit(1)
            return

        with connect(settings.db_path) as conn:
            if args.command == "scan":
                stats = run_scan(settings, conn)
                print(f"Scan complete: {stats}")
                return

            if args.command == "report":
                period = args.period
                message = run_report(settings, conn, period=period, send=args.send)
                print(message)
                return

            if args.command == "set-status":
                update_opportunity_status(conn, url=args.url, status=args.status, notes=args.notes)
                print(f"Updated status for {args.url} => {args.status}")
                return

            if args.command == "recent":
                rows = quick_recent_snapshot(conn, hours=args.hours)
                for r in rows[:30]:
                    print(f"[{r['fit_score']:>3}] {r['status']:<15} {r['title']}\n  {r['url']}")
                print(f"Total rows in window: {len(rows)}")
                return

            if args.command == "sync-commands":
                result = sync_telegram_commands(settings, conn)
                print(
                    "Telegram sync complete: "
                    f"updates_seen={result.updates_seen}, "
                    f"commands_seen={result.commands_seen}, "
                    f"commands_applied={result.commands_applied}, "
                    f"replies_sent={result.replies_sent}"
                )
                return

    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
