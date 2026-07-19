"""Pydantic schemas for commits, sessions, and weekly reports."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class CommitFile(BaseModel):
    filename: str
    patch: str | None = None
    additions: int = 0
    deletions: int = 0


class CommitSignals(BaseModel):
    lines_added: int = 0
    lines_removed: int = 0
    files_touched: int = 0
    test_file_ratio: float = 0.0
    message_length: int = 0
    conventional_commit: bool = False
    churn_files: list[str] = Field(default_factory=list)


class CommitData(BaseModel):
    sha: str
    repo: str
    message: str
    author_date: datetime
    additions: int = 0
    deletions: int = 0
    files: list[CommitFile] = Field(default_factory=list)
    signals: CommitSignals | None = None

    @property
    def total_lines_changed(self) -> int:
        return self.additions + self.deletions


class WorkSession(BaseModel):
    session_id: int
    commits: list[CommitData]
    start_time: datetime
    end_time: datetime
    heuristic_hours: float = 0.0

    @property
    def repos(self) -> list[str]:
        return sorted({c.repo for c in self.commits})

    @property
    def commit_count(self) -> int:
        return len(self.commits)


class SessionAnalysis(BaseModel):
    reasoning: str
    quality_score: float = Field(ge=1, le=10)
    estimated_hours: float = Field(ge=0)
    strengths: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)


class SessionAnalysisResult(BaseModel):
    session: WorkSession
    analysis: SessionAnalysis | None = None
    heuristic_hours: float = 0.0
    llm_hours: float = 0.0
    reconciled_hours: float = 0.0
    repo_context: str = ""
    truncated_diff: str = ""
    hours_flagged: bool = False


class DaySummary(BaseModel):
    date: str
    commit_count: int
    session_count: int
    heuristic_hours: float
    llm_hours: float
    avg_quality: float | None


class ConsistencyCheckResult(BaseModel):
    flagged_sessions: list[str] = Field(default_factory=list)
    weekly_strengths: list[str] = Field(default_factory=list)
    weekly_issues: list[str] = Field(default_factory=list)


class WeeklyReport(BaseModel):
    username: str
    days_analyzed: int
    sessions: list[SessionAnalysisResult]
    day_summaries: list[DaySummary]
    heuristic_hours_total: float
    llm_hours_total: float
    reconciled_hours_total: float
    avg_quality: float | None
    inconsistencies: list[str] = Field(default_factory=list)
    weekly_strengths: list[str] = Field(default_factory=list)
    weekly_issues: list[str] = Field(default_factory=list)
    caveat: str

    def model_dump_json(self, **kwargs: Any) -> str:
        return super().model_dump_json(indent=2, **kwargs)
