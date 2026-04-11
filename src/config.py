"""Configuration loading for MaintainerBot."""

from __future__ import annotations

import os
from dataclasses import dataclass


class ConfigError(ValueError):
    """Raised when required runtime configuration is missing or invalid."""


def _parse_bool(raw_value: str | None, default: bool) -> bool:
    if raw_value is None:
        return default
    return raw_value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_threshold(raw_value: str | None, default: float, key_name: str) -> float:
    if raw_value is None or raw_value.strip() == "":
        return default

    try:
        threshold = float(raw_value)
    except ValueError as exc:
        raise ConfigError(f"{key_name} must be a float between 0 and 1.") from exc

    if not 0.0 <= threshold <= 1.0:
        raise ConfigError(f"{key_name} must be between 0 and 1.")

    return threshold


@dataclass(frozen=True)
class LabelConfig:
    bug: str
    question: str
    duplicate: str
    spam: str
    needs_triage: str

    def for_category(self, category: str) -> str:
        if category == "bug":
            return self.bug
        if category == "question":
            return self.question
        if category == "duplicate":
            return self.duplicate
        if category == "spam":
            return self.spam
        return self.needs_triage


@dataclass(frozen=True)
class Config:
    openai_api_key: str
    github_token: str
    github_event_path: str
    github_output_path: str | None
    github_step_summary_path: str | None
    owner: str
    repo: str
    auto_reply: bool
    dry_run: bool
    debug: bool
    confidence_threshold: float
    duplicate_threshold: float
    labels: LabelConfig
    model: str = "gpt-4.1-mini"

    @classmethod
    def from_env(cls) -> "Config":
        openai_api_key = os.getenv("INPUT_OPENAI_API_KEY", "").strip()
        if not openai_api_key:
            raise ConfigError("INPUT_OPENAI_API_KEY is required.")

        github_token = os.getenv("INPUT_GITHUB_TOKEN", "").strip()
        if not github_token:
            raise ConfigError("INPUT_GITHUB_TOKEN is required.")

        github_event_path = os.getenv("GITHUB_EVENT_PATH", "").strip()
        if not github_event_path:
            raise ConfigError("GITHUB_EVENT_PATH is required.")

        repository = os.getenv("GITHUB_REPOSITORY", "").strip()
        if "/" not in repository:
            raise ConfigError("GITHUB_REPOSITORY must be in 'owner/repo' format.")
        owner, repo = repository.split("/", 1)

        confidence_threshold = _parse_threshold(
            os.getenv("INPUT_CONFIDENCE_THRESHOLD"),
            default=0.70,
            key_name="INPUT_CONFIDENCE_THRESHOLD",
        )
        duplicate_threshold = _parse_threshold(
            os.getenv("INPUT_DUPLICATE_THRESHOLD"),
            default=0.90,
            key_name="INPUT_DUPLICATE_THRESHOLD",
        )

        labels = LabelConfig(
            bug=os.getenv("INPUT_LABEL_BUG", "bug").strip() or "bug",
            question=os.getenv("INPUT_LABEL_QUESTION", "question").strip() or "question",
            duplicate=os.getenv("INPUT_LABEL_DUPLICATE", "duplicate").strip() or "duplicate",
            spam=os.getenv("INPUT_LABEL_SPAM", "spam").strip() or "spam",
            needs_triage=(
                os.getenv("INPUT_LABEL_NEEDS_TRIAGE", "needs-triage").strip()
                or "needs-triage"
            ),
        )

        return cls(
            openai_api_key=openai_api_key,
            github_token=github_token,
            github_event_path=github_event_path,
            github_output_path=os.getenv("GITHUB_OUTPUT"),
            github_step_summary_path=os.getenv("GITHUB_STEP_SUMMARY"),
            owner=owner,
            repo=repo,
            auto_reply=_parse_bool(os.getenv("INPUT_AUTO_REPLY"), default=False),
            dry_run=_parse_bool(os.getenv("INPUT_DRY_RUN"), default=False),
            debug=_parse_bool(os.getenv("INPUT_DEBUG"), default=False),
            confidence_threshold=confidence_threshold,
            duplicate_threshold=duplicate_threshold,
            labels=labels,
        )
