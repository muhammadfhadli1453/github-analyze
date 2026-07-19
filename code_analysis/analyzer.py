"""Orchestrate GitHub pull, sessionization, LLM analysis, and reconciliation."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Callable

from code_analysis.config import CAVEAT, DIFF_LINE_THRESHOLD, Settings
from code_analysis.github_client import GitHubClient, combine_session_diff, truncate_diff
from code_analysis.llm_client import LLMClient
from code_analysis.models import (
    DaySummary,
    SessionAnalysisResult,
    WeeklyReport,
    WorkSession,
)
from code_analysis.sessionizer import sessionize_commits

LogFn = Callable[[str], None]


def _noop_log(_msg: str) -> None:
    pass


def reconcile_session_hours(heuristic: float, llm: float) -> tuple[float, bool, str | None]:
    """Return reconciled hours, whether flagged, and optional inconsistency message."""
    if heuristic <= 0 and llm <= 0:
        return 0.0, False, None
    if heuristic <= 0:
        return llm, False, None
    if llm <= 0:
        return heuristic, False, None

    ratio = llm / heuristic
    flagged = ratio > 2.0 or ratio < 0.5

    if flagged:
        reconciled = (heuristic + llm) / 2.0
        msg = (
            f"Session hours mismatch: heuristic={heuristic:.2f}h, LLM={llm:.2f}h "
            f"(ratio={ratio:.2f}); using average={reconciled:.2f}h"
        )
        return reconciled, True, msg

    reconciled = math.sqrt(heuristic * llm)
    return reconciled, False, None


class Analyzer:
    def __init__(self, settings: Settings, log: LogFn = _noop_log):
        self.settings = settings
        self.log = log
        self.github = GitHubClient(settings, log=log)

    def run(
        self,
        username: str,
        days: int,
        repo_filter: list[str] | None = None,
        use_llm: bool = True,
    ) -> WeeklyReport:
        repos = repo_filter or self.settings.github_repos
        commits = self.github.fetch_commits(username, days, repos)
        self.github.compute_signals(commits)
        sessions = sessionize_commits(commits)

        llm: LLMClient | None = None
        if use_llm:
            llm = LLMClient(self.settings, log=self.log)

        session_results: list[SessionAnalysisResult] = []
        inconsistencies: list[str] = []

        for i, session in enumerate(sessions):
            prev_gap: float | None = None
            if i > 0:
                prev_gap = (
                    session.start_time - sessions[i - 1].end_time
                ).total_seconds() / 3600.0

            all_files = [f for c in session.commits for f in c.files]
            combined = combine_session_diff(session.commits)
            combined_lines = combined.count("\n") + 1 if combined else 0
            if combined_lines > DIFF_LINE_THRESHOLD:
                truncated, was_truncated = truncate_diff(all_files)
                if combined:
                    messages = "\n".join(
                        f"=== Commit {c.sha[:7]} ({c.repo}) ===\n{c.message.strip()}"
                        for c in session.commits
                    )
                    truncated = f"{messages}\n\n{truncated}"
            else:
                truncated = combined
                was_truncated = False

            primary_repo = session.commits[0].repo if session.commits else ""
            repo_context = self.github.get_repo_context(primary_repo)

            heuristic = session.heuristic_hours
            analysis = None
            llm_hours = 0.0
            reconciled = heuristic
            flagged = False

            if llm:
                self.log(f"Analyzing session {session.session_id} ({len(session.commits)} commits)...")
                analysis = llm.analyze_session(
                    session,
                    heuristic,
                    repo_context,
                    truncated,
                    was_truncated,
                    prev_gap,
                )
                llm_hours = analysis.estimated_hours
                reconciled, flagged, msg = reconcile_session_hours(heuristic, llm_hours)
                if msg:
                    inconsistencies.append(msg)
            else:
                reconciled = heuristic

            session_results.append(
                SessionAnalysisResult(
                    session=session,
                    analysis=analysis,
                    heuristic_hours=heuristic,
                    llm_hours=llm_hours,
                    reconciled_hours=reconciled,
                    repo_context=repo_context,
                    truncated_diff=truncated,
                    hours_flagged=flagged,
                )
            )

        weekly_strengths: list[str] = []
        weekly_issues: list[str] = []

        if llm and session_results:
            summaries = []
            for sr in session_results:
                summaries.append(
                    {
                        "session_id": sr.session.session_id,
                        "repos": sr.session.repos,
                        "commits": sr.session.commit_count,
                        "heuristic_hours": sr.heuristic_hours,
                        "llm_hours": sr.llm_hours,
                        "quality_score": sr.analysis.quality_score if sr.analysis else None,
                        "reasoning_snippet": (
                            sr.analysis.reasoning[:200] if sr.analysis else ""
                        ),
                    }
                )
            check = llm.consistency_check(summaries)
            inconsistencies.extend(check.flagged_sessions)
            weekly_strengths = check.weekly_strengths
            weekly_issues = check.weekly_issues

        heuristic_total = sum(sr.heuristic_hours for sr in session_results)
        llm_total = sum(sr.llm_hours for sr in session_results)
        reconciled_total = sum(sr.reconciled_hours for sr in session_results)

        quality_scores = [
            sr.analysis.quality_score for sr in session_results if sr.analysis
        ]
        avg_quality = sum(quality_scores) / len(quality_scores) if quality_scores else None

        day_summaries = _build_day_summaries(session_results)

        return WeeklyReport(
            username=username,
            days_analyzed=days,
            sessions=session_results,
            day_summaries=day_summaries,
            heuristic_hours_total=heuristic_total,
            llm_hours_total=llm_total,
            reconciled_hours_total=reconciled_total,
            avg_quality=avg_quality,
            inconsistencies=inconsistencies,
            weekly_strengths=weekly_strengths,
            weekly_issues=weekly_issues,
            caveat=CAVEAT,
        )


def _build_day_summaries(results: list[SessionAnalysisResult]) -> list[DaySummary]:
    by_day: dict[str, list[SessionAnalysisResult]] = defaultdict(list)
    for sr in results:
        day = sr.session.start_time.date().isoformat()
        by_day[day].append(sr)

    summaries: list[DaySummary] = []
    for day in sorted(by_day.keys()):
        day_results = by_day[day]
        commits = sum(sr.session.commit_count for sr in day_results)
        heuristic = sum(sr.heuristic_hours for sr in day_results)
        llm_h = sum(sr.llm_hours for sr in day_results)
        scores = [sr.analysis.quality_score for sr in day_results if sr.analysis]
        avg_q = sum(scores) / len(scores) if scores else None
        summaries.append(
            DaySummary(
                date=day,
                commit_count=commits,
                session_count=len(day_results),
                heuristic_hours=heuristic,
                llm_hours=llm_h,
                avg_quality=avg_q,
            )
        )
    return summaries
