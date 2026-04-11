"""Entry point for MaintainerBot GitHub Action."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from classifier import ClassificationResult, IssueClassifier
from config import Config, ConfigError
from github_client import GitHubAPIError, GitHubClient, SimilarIssue
from templates import build_reply


def _log(message: str) -> None:
    print(f"[maintainerbot] {message}")


def _truncate_issue_body(body: str, first_chunk: int = 1500, last_chunk: int = 500) -> str:
    if len(body) <= first_chunk + last_chunk:
        return body
    return f"{body[:first_chunk]}\n[...truncated...]\n{body[-last_chunk:]}"


def _write_output(output_path: str | None, key: str, value: str) -> None:
    if not output_path:
        return
    safe_value = value.replace("\n", "%0A")
    with Path(output_path).open("a", encoding="utf-8") as output_file:
        output_file.write(f"{key}={safe_value}\n")


def _write_summary(summary_path: str | None, summary_text: str) -> None:
    if not summary_path:
        return
    with Path(summary_path).open("a", encoding="utf-8") as summary_file:
        summary_file.write(summary_text)


def _load_issue_from_event(event_path: str) -> dict[str, object]:
    with Path(event_path).open("r", encoding="utf-8") as event_file:
        payload = json.load(event_file)
    issue = payload.get("issue")
    if not isinstance(issue, dict):
        raise ValueError("Event payload does not contain an issue object.")
    return issue


def _meets_confidence(result: ClassificationResult, config: Config) -> bool:
    threshold = (
        config.duplicate_threshold
        if result.category == "duplicate"
        else config.confidence_threshold
    )
    return result.confidence >= threshold


def _build_summary(
    *,
    issue_number: int,
    category: str,
    confidence: float,
    label_applied: str,
    duplicate_of: int | None,
    dry_run: bool,
    did_comment: bool,
) -> str:
    duplicate_value = str(duplicate_of) if duplicate_of is not None else "-"
    return (
        "## MaintainerBot Result\n\n"
        "| Field | Value |\n"
        "| --- | --- |\n"
        f"| issue_number | {issue_number} |\n"
        f"| category | {category} |\n"
        f"| confidence | {confidence:.2f} |\n"
        f"| label_applied | {label_applied} |\n"
        f"| duplicate_of | {duplicate_value} |\n"
        f"| dry_run | {str(dry_run).lower()} |\n"
        f"| did_comment | {str(did_comment).lower()} |\n\n"
    )


def run() -> int:
    try:
        config = Config.from_env()
    except ConfigError as exc:
        _log(f"Configuration error: {exc}")
        return 1

    try:
        issue = _load_issue_from_event(config.github_event_path)
    except Exception as exc:  # noqa: BLE001
        _log(f"Failed to read issue payload: {exc}")
        return 1

    issue_number = int(issue.get("number", 0))
    issue_title = str(issue.get("title") or "").strip()
    issue_body = str(issue.get("body") or "")

    if not issue_title:
        result = ClassificationResult(
            category="needs-triage",
            confidence=0.0,
            reasoning="empty title",
            duplicate_of=None,
        )
        similar_issues: list[SimilarIssue] = []
    else:
        truncated_body = _truncate_issue_body(issue_body)
        classifier = IssueClassifier(config.openai_api_key, model=config.model)
        github_client = GitHubClient(config.github_token)
        try:
            try:
                similar_issues = github_client.search_similar_issues(
                    config.owner,
                    config.repo,
                    issue_title,
                    current_issue_number=issue_number,
                )
            except GitHubAPIError as exc:
                if exc.retryable or exc.status_code in {403, 429}:
                    _log(f"Search fallback to needs-triage: {exc}")
                    similar_issues = []
                    result = ClassificationResult(
                        category="needs-triage",
                        confidence=0.0,
                        reasoning="github search unavailable",
                        duplicate_of=None,
                    )
                else:
                    raise
            else:
                result = classifier.classify(
                    title=issue_title,
                    body=truncated_body,
                    similar_issues=similar_issues,
                )
        finally:
            github_client.close()

    if not config.debug:
        _log(
            "classification="
            f"{result.category} confidence={result.confidence:.2f} "
            f"issue_number={issue_number}"
        )
    else:
        _log(
            "classification_details="
            f"{result.category} confidence={result.confidence:.2f} "
            f"reasoning={result.reasoning!r} issue_number={issue_number}"
        )

    if result.category == "duplicate" and result.confidence < config.duplicate_threshold:
        result = ClassificationResult(
            category="needs-triage",
            confidence=result.confidence,
            reasoning="duplicate below duplicate_threshold",
            duplicate_of=None,
        )
    elif result.confidence < config.confidence_threshold:
        result = ClassificationResult(
            category="needs-triage",
            confidence=result.confidence,
            reasoning="below confidence_threshold",
            duplicate_of=None,
        )

    label_to_apply = config.labels.for_category(result.category)
    did_comment = False
    github_warning = None

    if not config.dry_run:
        github_client = GitHubClient(config.github_token)
        try:
            github_client.add_label(config.owner, config.repo, issue_number, label_to_apply)
            if config.auto_reply and _meets_confidence(result, config):
                reply = build_reply(result.category, duplicate_of=result.duplicate_of)
                if reply:
                    already_commented = github_client.check_bot_already_commented(
                        config.owner, config.repo, issue_number
                    )
                    if not already_commented:
                        github_client.post_comment(
                            config.owner,
                            config.repo,
                            issue_number,
                            reply,
                        )
                        did_comment = True
        except GitHubAPIError as exc:
            if exc.retryable or exc.status_code in {403, 429}:
                github_warning = str(exc)
                _log(f"GitHub write warning, continuing: {exc}")
            else:
                _log(f"GitHub write failed: {exc}")
                return 1
        finally:
            github_client.close()
    else:
        _log("Dry-run enabled: skipped GitHub label/comment writes.")

    _write_output(config.github_output_path, "category", result.category)
    _write_output(config.github_output_path, "confidence", f"{result.confidence:.4f}")
    _write_output(config.github_output_path, "label_applied", label_to_apply)
    _write_output(
        config.github_output_path,
        "duplicate_of",
        str(result.duplicate_of) if result.duplicate_of is not None else "",
    )

    summary = _build_summary(
        issue_number=issue_number,
        category=result.category,
        confidence=result.confidence,
        label_applied=label_to_apply,
        duplicate_of=result.duplicate_of,
        dry_run=config.dry_run,
        did_comment=did_comment,
    )
    if github_warning:
        summary += f"\n> Warning: {github_warning}\n"
    _write_summary(config.github_step_summary_path, summary)

    return 0


if __name__ == "__main__":
    sys.exit(run())
