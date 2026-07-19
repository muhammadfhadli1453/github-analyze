"""Anthropic LLM client with structured output parsing."""

from __future__ import annotations

import json
import re
from typing import Callable

import anthropic

from code_analysis.config import MAX_LLM_RETRIES, MODEL_ID, Settings
from code_analysis.models import ConsistencyCheckResult, SessionAnalysis, WorkSession
from code_analysis.prompts import (
    CONSISTENCY_SYSTEM_PROMPT,
    SYSTEM_PROMPT,
    build_consistency_prompt,
    build_session_prompt,
)

LogFn = Callable[[str], None]


def _noop_log(_msg: str) -> None:
    pass


def _extract_json(text: str) -> dict:
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", text)
        if match:
            return json.loads(match.group())
        raise


class LLMClient:
    def __init__(self, settings: Settings, log: LogFn = _noop_log):
        if not settings.anthropic_api_key:
            raise ValueError("ANTHROPIC_API_KEY is required for LLM analysis")
        self.client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
        self.log = log

    def analyze_session(
        self,
        session: WorkSession,
        heuristic_hours: float,
        repo_context: str,
        truncated_diff: str,
        diff_was_truncated: bool,
        time_since_previous_session_hours: float | None,
    ) -> SessionAnalysis:
        user_prompt = build_session_prompt(
            session,
            heuristic_hours,
            repo_context,
            truncated_diff,
            diff_was_truncated,
            time_since_previous_session_hours,
        )

        last_error: Exception | None = None
        for attempt in range(MAX_LLM_RETRIES):
            try:
                response = self.client.messages.create(
                    model=MODEL_ID,
                    max_tokens=2048,
                    system=SYSTEM_PROMPT,
                    messages=[{"role": "user", "content": user_prompt}],
                )
                raw = response.content[0].text
                data = _extract_json(raw)
                return SessionAnalysis.model_validate(data)
            except (json.JSONDecodeError, anthropic.APIError, ValueError) as e:
                last_error = e
                self.log(f"LLM parse attempt {attempt + 1} failed: {e}")
                user_prompt += f"\n\nPrevious response was invalid: {e}. Respond with valid JSON only."

        raise RuntimeError(f"Failed to parse LLM response after {MAX_LLM_RETRIES} attempts: {last_error}")

    def consistency_check(self, session_summaries: list[dict]) -> ConsistencyCheckResult:
        user_prompt = build_consistency_prompt(session_summaries)
        last_error: Exception | None = None

        for attempt in range(MAX_LLM_RETRIES):
            try:
                response = self.client.messages.create(
                    model=MODEL_ID,
                    max_tokens=2048,
                    system=CONSISTENCY_SYSTEM_PROMPT,
                    messages=[{"role": "user", "content": user_prompt}],
                )
                raw = response.content[0].text
                data = _extract_json(raw)
                return ConsistencyCheckResult.model_validate(data)
            except (json.JSONDecodeError, anthropic.APIError, ValueError) as e:
                last_error = e
                self.log(f"Consistency check attempt {attempt + 1} failed: {e}")

        self.log(f"Consistency check failed, returning empty result: {last_error}")
        return ConsistencyCheckResult()
