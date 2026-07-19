"""CLI entrypoint for code analysis."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from rich.console import Console

from code_analysis.analyzer import Analyzer
from code_analysis.config import DEFAULT_DAYS, Settings
from code_analysis.report import export_json, export_markdown, render_terminal


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Analyze GitHub commits for code quality and estimated hours."
    )
    parser.add_argument("--user", help="GitHub username (default: GITHUB_USERNAME from .env)")
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS, help="Days to look back")
    parser.add_argument(
        "--repos",
        help="Comma-separated owner/repo filter (overrides GITHUB_REPOS)",
    )
    parser.add_argument(
        "--export",
        metavar="PATH",
        help="Export report to .md or .json file",
    )
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="Skip LLM analysis (GitHub pull + sessionizer only)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    settings = Settings.from_env()
    username = args.user or settings.github_username
    if not username:
        print("Error: provide --user or set GITHUB_USERNAME in .env", file=sys.stderr)
        return 1

    repo_filter: list[str] | None = None
    if args.repos:
        repo_filter = [r.strip() for r in args.repos.split(",") if r.strip()]
    elif settings.github_repos:
        repo_filter = settings.github_repos

    console = Console()
    log = lambda msg: console.print(f"[dim]{msg}[/dim]")

    analyzer = Analyzer(settings, log=log)
    report = analyzer.run(
        username=username,
        days=args.days,
        repo_filter=repo_filter,
        use_llm=not args.no_llm,
    )

    render_terminal(report, console=console)

    if args.export:
        path = Path(args.export)
        if path.suffix.lower() == ".json":
            export_json(report, path)
        else:
            export_markdown(report, path)
        console.print(f"\n[green]Exported to {path}[/green]")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
