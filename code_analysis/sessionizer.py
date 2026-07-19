"""Group commits into work sessions and compute heuristic hours."""

from __future__ import annotations

from datetime import timedelta

from code_analysis.config import MAX_SESSION_HOURS, MIN_SESSION_MINUTES, SESSION_GAP_MINUTES
from code_analysis.models import CommitData, WorkSession


def _session_duration_hours(start, end, commit_count: int) -> float:
    if commit_count == 1:
        return MIN_SESSION_MINUTES / 60.0

    delta = end - start
    minutes = delta.total_seconds() / 60.0
    minutes = max(minutes, MIN_SESSION_MINUTES)
    hours = minutes / 60.0
    return min(hours, MAX_SESSION_HOURS)


def sessionize_commits(commits: list[CommitData]) -> list[WorkSession]:
    """Group commits globally by timestamp gaps into work sessions."""
    if not commits:
        return []

    sorted_commits = sorted(commits, key=lambda c: c.author_date)
    gap = timedelta(minutes=SESSION_GAP_MINUTES)
    sessions: list[WorkSession] = []
    current_group: list[CommitData] = [sorted_commits[0]]

    for commit in sorted_commits[1:]:
        prev = current_group[-1]
        if commit.author_date - prev.author_date > gap:
            sessions.append(_make_session(len(sessions), current_group))
            current_group = [commit]
        else:
            current_group.append(commit)

    sessions.append(_make_session(len(sessions), current_group))
    return sessions


def _make_session(session_id: int, commits: list[CommitData]) -> WorkSession:
    start = commits[0].author_date
    end = commits[-1].author_date
    hours = _session_duration_hours(start, end, len(commits))
    return WorkSession(
        session_id=session_id,
        commits=commits,
        start_time=start,
        end_time=end,
        heuristic_hours=hours,
    )
