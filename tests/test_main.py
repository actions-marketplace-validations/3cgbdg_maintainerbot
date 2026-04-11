from __future__ import annotations

import json
from pathlib import Path

import main
from classifier import ClassificationResult
from github_client import SimilarIssue


def _parse_outputs(output_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not output_path.exists():
        return values
    for line in output_path.read_text(encoding="utf-8").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    return values


class _FakeIssueClassifier:
    next_result = ClassificationResult("bug", 0.95, "looks like a bug", None)
    calls = 0
    last_body = ""
    raise_if_called = False

    def __init__(self, api_key: str, model: str) -> None:  # noqa: ARG002
        pass

    def classify(self, *, title: str, body: str, similar_issues: list[SimilarIssue]) -> ClassificationResult:  # noqa: ARG002
        if self.raise_if_called:
            raise AssertionError("Classifier should not be called.")
        _FakeIssueClassifier.calls += 1
        _FakeIssueClassifier.last_body = body
        return _FakeIssueClassifier.next_result


class _FakeGitHubClient:
    similar_issues = [SimilarIssue(2, "similar bug", "url")]
    search_calls = 0
    add_label_calls = 0
    comment_calls = 0
    already_commented = False
    labels: list[str] = []

    def __init__(self, token: str) -> None:  # noqa: ARG002
        pass

    @classmethod
    def reset(cls) -> None:
        cls.search_calls = 0
        cls.add_label_calls = 0
        cls.comment_calls = 0
        cls.already_commented = False
        cls.labels = []

    def close(self) -> None:
        return None

    def search_similar_issues(self, owner: str, repo: str, title: str, current_issue_number: int) -> list[SimilarIssue]:  # noqa: ARG002
        _FakeGitHubClient.search_calls += 1
        return self.similar_issues

    def add_label(self, owner: str, repo: str, issue_number: int, label: str) -> None:  # noqa: ARG002
        _FakeGitHubClient.add_label_calls += 1
        _FakeGitHubClient.labels.append(label)

    def check_bot_already_commented(self, owner: str, repo: str, issue_number: int) -> bool:  # noqa: ARG002
        return _FakeGitHubClient.already_commented

    def post_comment(self, owner: str, repo: str, issue_number: int, body: str) -> None:  # noqa: ARG002
        _FakeGitHubClient.comment_calls += 1


def _set_common_env(monkeypatch, tmp_path: Path, event: dict) -> tuple[Path, Path]:
    event_path = tmp_path / "event.json"
    output_path = tmp_path / "github_output.txt"
    summary_path = tmp_path / "summary.md"
    event_path.write_text(json.dumps(event), encoding="utf-8")

    monkeypatch.setenv("INPUT_OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("INPUT_GITHUB_TOKEN", "gh-test")
    monkeypatch.setenv("INPUT_AUTO_REPLY", "true")
    monkeypatch.setenv("INPUT_DRY_RUN", "false")
    monkeypatch.setenv("INPUT_DEBUG", "false")
    monkeypatch.setenv("INPUT_CONFIDENCE_THRESHOLD", "0.7")
    monkeypatch.setenv("INPUT_DUPLICATE_THRESHOLD", "0.9")
    monkeypatch.setenv("INPUT_LABEL_BUG", "bug")
    monkeypatch.setenv("INPUT_LABEL_QUESTION", "question")
    monkeypatch.setenv("INPUT_LABEL_DUPLICATE", "duplicate")
    monkeypatch.setenv("INPUT_LABEL_SPAM", "spam")
    monkeypatch.setenv("INPUT_LABEL_NEEDS_TRIAGE", "needs-triage")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_path))
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    monkeypatch.setenv("GITHUB_OUTPUT", str(output_path))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary_path))

    return output_path, summary_path


def test_main_normal_flow_writes_outputs_and_comment(monkeypatch, tmp_path: Path) -> None:
    _FakeGitHubClient.reset()
    _FakeIssueClassifier.calls = 0
    _FakeIssueClassifier.raise_if_called = False
    _FakeIssueClassifier.next_result = ClassificationResult("bug", 0.95, "valid bug", None)

    output_path, summary_path = _set_common_env(
        monkeypatch,
        tmp_path,
        {"issue": {"number": 7, "title": "Crash on start", "body": "details"}},
    )

    monkeypatch.setattr(main, "IssueClassifier", _FakeIssueClassifier)
    monkeypatch.setattr(main, "GitHubClient", _FakeGitHubClient)

    exit_code = main.run()
    assert exit_code == 0
    assert _FakeIssueClassifier.calls == 1
    assert _FakeGitHubClient.add_label_calls == 1
    assert _FakeGitHubClient.comment_calls == 1

    outputs = _parse_outputs(output_path)
    assert outputs["category"] == "bug"
    assert outputs["label_applied"] == "bug"
    assert "did_comment | true" in summary_path.read_text(encoding="utf-8")


def test_main_handles_null_body(monkeypatch, tmp_path: Path) -> None:
    _FakeGitHubClient.reset()
    _FakeIssueClassifier.calls = 0
    _FakeIssueClassifier.raise_if_called = False
    _FakeIssueClassifier.next_result = ClassificationResult("question", 0.8, "question", None)

    _set_common_env(
        monkeypatch,
        tmp_path,
        {"issue": {"number": 8, "title": "How to install?", "body": None}},
    )
    monkeypatch.setattr(main, "IssueClassifier", _FakeIssueClassifier)
    monkeypatch.setattr(main, "GitHubClient", _FakeGitHubClient)

    assert main.run() == 0
    assert _FakeIssueClassifier.last_body == ""


def test_main_empty_title_defaults_to_needs_triage(monkeypatch, tmp_path: Path) -> None:
    _FakeGitHubClient.reset()
    _FakeIssueClassifier.raise_if_called = True

    output_path, _ = _set_common_env(
        monkeypatch,
        tmp_path,
        {"issue": {"number": 9, "title": "", "body": "content"}},
    )
    monkeypatch.setattr(main, "IssueClassifier", _FakeIssueClassifier)
    monkeypatch.setattr(main, "GitHubClient", _FakeGitHubClient)

    assert main.run() == 0
    outputs = _parse_outputs(output_path)
    assert outputs["category"] == "needs-triage"
    assert outputs["label_applied"] == "needs-triage"


def test_main_dry_run_skips_github_writes(monkeypatch, tmp_path: Path) -> None:
    _FakeGitHubClient.reset()
    _FakeIssueClassifier.raise_if_called = False
    _FakeIssueClassifier.next_result = ClassificationResult("bug", 0.91, "bug", None)

    output_path, _ = _set_common_env(
        monkeypatch,
        tmp_path,
        {"issue": {"number": 10, "title": "Bug", "body": "body"}},
    )
    monkeypatch.setenv("INPUT_DRY_RUN", "true")
    monkeypatch.setattr(main, "IssueClassifier", _FakeIssueClassifier)
    monkeypatch.setattr(main, "GitHubClient", _FakeGitHubClient)

    assert main.run() == 0
    outputs = _parse_outputs(output_path)
    assert outputs["category"] == "bug"
    assert _FakeGitHubClient.add_label_calls == 0
    assert _FakeGitHubClient.comment_calls == 0


def test_main_duplicate_below_threshold_becomes_needs_triage(monkeypatch, tmp_path: Path) -> None:
    _FakeGitHubClient.reset()
    _FakeIssueClassifier.raise_if_called = False
    _FakeIssueClassifier.next_result = ClassificationResult("duplicate", 0.85, "similar", 2)

    output_path, _ = _set_common_env(
        monkeypatch,
        tmp_path,
        {"issue": {"number": 11, "title": "Same bug", "body": "body"}},
    )
    monkeypatch.setattr(main, "IssueClassifier", _FakeIssueClassifier)
    monkeypatch.setattr(main, "GitHubClient", _FakeGitHubClient)

    assert main.run() == 0
    outputs = _parse_outputs(output_path)
    assert outputs["category"] == "needs-triage"
    assert outputs["label_applied"] == "needs-triage"


def test_main_rerun_skips_duplicate_comment(monkeypatch, tmp_path: Path) -> None:
    _FakeGitHubClient.reset()
    _FakeGitHubClient.already_commented = True
    _FakeIssueClassifier.raise_if_called = False
    _FakeIssueClassifier.next_result = ClassificationResult("question", 0.9, "question", None)

    _, summary_path = _set_common_env(
        monkeypatch,
        tmp_path,
        {"issue": {"number": 12, "title": "How?", "body": "body"}},
    )
    monkeypatch.setattr(main, "IssueClassifier", _FakeIssueClassifier)
    monkeypatch.setattr(main, "GitHubClient", _FakeGitHubClient)

    assert main.run() == 0
    assert _FakeGitHubClient.comment_calls == 0
    assert "did_comment | false" in summary_path.read_text(encoding="utf-8")
