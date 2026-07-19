"""Terminal and file report rendering."""

from __future__ import annotations

from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from code_analysis.models import WeeklyReport


def render_terminal(report: WeeklyReport, console: Console | None = None) -> None:
    console = console or Console()

    console.print(
        Panel(
            f"[bold]Weekly Code Analysis[/bold]\n"
            f"User: {report.username} | Period: {report.days_analyzed} days",
            title="Report",
        )
    )

    if not report.sessions:
        console.print("[yellow]No commits found in the specified period.[/yellow]")
        console.print(f"\n[dim]{report.caveat}[/dim]")
        return

    day_table = Table(title="Per-Day Summary")
    day_table.add_column("Date")
    day_table.add_column("Commits", justify="right")
    day_table.add_column("Sessions", justify="right")
    day_table.add_column("Heuristic hrs", justify="right")
    day_table.add_column("LLM hrs", justify="right")
    day_table.add_column("Avg quality", justify="right")

    for day in report.day_summaries:
        avg = f"{day.avg_quality:.1f}" if day.avg_quality is not None else "—"
        day_table.add_row(
            day.date,
            str(day.commit_count),
            str(day.session_count),
            f"{day.heuristic_hours:.2f}",
            f"{day.llm_hours:.2f}" if day.llm_hours else "—",
            avg,
        )
    console.print(day_table)

    for sr in report.sessions:
        session = sr.session
        quality = f"{sr.analysis.quality_score:.1f}/10" if sr.analysis else "—"
        title = (
            f"Session {session.session_id} | {session.start_time.strftime('%Y-%m-%d %H:%M')} "
            f"| {', '.join(session.repos)}"
        )
        body_lines = [
            f"Commits: {session.commit_count}",
            f"Heuristic: {sr.heuristic_hours:.2f}h | LLM: {sr.llm_hours:.2f}h | "
            f"Reconciled: {sr.reconciled_hours:.2f}h",
            f"Quality: {quality}",
        ]
        if sr.analysis:
            body_lines.append(f"\nReasoning: {sr.analysis.reasoning[:400]}...")
            if sr.analysis.strengths:
                body_lines.append(f"Strengths: {', '.join(sr.analysis.strengths)}")
            if sr.analysis.issues:
                body_lines.append(f"Issues: {', '.join(sr.analysis.issues)}")
        if sr.hours_flagged:
            body_lines.append("[yellow]Hours estimate flagged (heuristic vs LLM mismatch)[/yellow]")

        console.print(Panel("\n".join(body_lines), title=title))

    totals = Table(title="Weekly Totals")
    totals.add_column("Metric")
    totals.add_column("Value", justify="right")
    totals.add_row("Heuristic hours", f"{report.heuristic_hours_total:.2f}")
    totals.add_row("LLM hours", f"{report.llm_hours_total:.2f}" if report.llm_hours_total else "—")
    totals.add_row("Reconciled hours", f"{report.reconciled_hours_total:.2f}")
    if report.avg_quality is not None:
        totals.add_row("Average quality", f"{report.avg_quality:.1f}/10")
    console.print(totals)

    if report.weekly_strengths:
        console.print(Panel("\n".join(f"• {s}" for s in report.weekly_strengths), title="Weekly Strengths"))
    if report.weekly_issues:
        console.print(Panel("\n".join(f"• {i}" for i in report.weekly_issues), title="Recurring Issues"))

    if report.inconsistencies:
        inc_text = Text()
        for item in report.inconsistencies:
            inc_text.append(f"• {item}\n", style="yellow")
        console.print(Panel(inc_text, title="Flagged Inconsistencies"))

    console.print(f"\n[dim]{report.caveat}[/dim]")


def export_markdown(report: WeeklyReport, path: Path) -> None:
    lines = [
        f"# Weekly Code Analysis — {report.username}",
        "",
        f"Period: last {report.days_analyzed} days",
        "",
        "## Per-Day Summary",
        "",
        "| Date | Commits | Sessions | Heuristic hrs | LLM hrs | Avg quality |",
        "|------|---------|----------|---------------|---------|-------------|",
    ]
    for day in report.day_summaries:
        avg = f"{day.avg_quality:.1f}" if day.avg_quality is not None else "—"
        llm = f"{day.llm_hours:.2f}" if day.llm_hours else "—"
        lines.append(
            f"| {day.date} | {day.commit_count} | {day.session_count} | "
            f"{day.heuristic_hours:.2f} | {llm} | {avg} |"
        )

    lines.extend(["", "## Sessions", ""])
    for sr in report.sessions:
        s = sr.session
        lines.append(f"### Session {s.session_id} — {s.start_time.strftime('%Y-%m-%d %H:%M')}")
        lines.append(f"- Repos: {', '.join(s.repos)}")
        lines.append(f"- Commits: {s.commit_count}")
        lines.append(
            f"- Hours: heuristic={sr.heuristic_hours:.2f}, LLM={sr.llm_hours:.2f}, "
            f"reconciled={sr.reconciled_hours:.2f}"
        )
        if sr.analysis:
            lines.append(f"- Quality: {sr.analysis.quality_score:.1f}/10")
            lines.append(f"- Reasoning: {sr.analysis.reasoning}")
            if sr.analysis.strengths:
                lines.append(f"- Strengths: {', '.join(sr.analysis.strengths)}")
            if sr.analysis.issues:
                lines.append(f"- Issues: {', '.join(sr.analysis.issues)}")
        lines.append("")

    lines.extend(
        [
            "## Weekly Totals",
            "",
            f"- Heuristic hours: {report.heuristic_hours_total:.2f}",
            f"- LLM hours: {report.llm_hours_total:.2f}",
            f"- Reconciled hours: {report.reconciled_hours_total:.2f}",
        ]
    )
    if report.avg_quality is not None:
        lines.append(f"- Average quality: {report.avg_quality:.1f}/10")

    if report.weekly_strengths:
        lines.extend(["", "## Weekly Strengths", ""])
        lines.extend(f"- {s}" for s in report.weekly_strengths)

    if report.weekly_issues:
        lines.extend(["", "## Recurring Issues", ""])
        lines.extend(f"- {i}" for i in report.weekly_issues)

    if report.inconsistencies:
        lines.extend(["", "## Flagged Inconsistencies", ""])
        lines.extend(f"- {i}" for i in report.inconsistencies)

    lines.extend(["", "## Caveat", "", report.caveat])
    path.write_text("\n".join(lines), encoding="utf-8")


def export_json(report: WeeklyReport, path: Path) -> None:
    path.write_text(report.model_dump_json(), encoding="utf-8")
