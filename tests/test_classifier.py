from __future__ import annotations

import json

from classifier import IssueClassifier
from github_client import SimilarIssue


class _FakeCompletions:
    def __init__(self, payload: str) -> None:
        self._payload = payload

    def create(self, **kwargs):  # noqa: ANN003
        message = type("Message", (), {"content": self._payload})()
        choice = type("Choice", (), {"message": message})()
        return type("Resp", (), {"choices": [choice]})()


class _FakeClient:
    def __init__(self, payload: str) -> None:
        self.chat = type("Chat", (), {"completions": _FakeCompletions(payload)})()


def test_classifier_parses_valid_response() -> None:
    payload = json.dumps(
        {
            "category": "bug",
            "confidence": 0.92,
            "reasoning": "Contains a reproducible failure.",
            "duplicate_of": None,
        }
    )
    classifier = IssueClassifier("test", client=_FakeClient(payload))

    result = classifier.classify(
        title="App crashes on startup",
        body="Steps to reproduce...",
        similar_issues=[SimilarIssue(number=12, title="Startup crash", html_url="")],
    )

    assert result.category == "bug"
    assert result.confidence == 0.92
    assert result.duplicate_of is None


def test_classifier_defaults_to_needs_triage_for_invalid_json() -> None:
    classifier = IssueClassifier("test", client=_FakeClient("{not-json}"))
    result = classifier.classify(title="Title", body="Body", similar_issues=[])
    assert result.category == "needs-triage"
    assert result.confidence == 0.0


def test_classifier_defaults_to_needs_triage_for_unknown_category() -> None:
    payload = json.dumps(
        {
            "category": "feature",
            "confidence": 0.88,
            "reasoning": "Unknown category",
            "duplicate_of": None,
        }
    )
    classifier = IssueClassifier("test", client=_FakeClient(payload))
    result = classifier.classify(title="Title", body="Body", similar_issues=[])
    assert result.category == "needs-triage"


def test_classifier_rejects_hallucinated_duplicate_reference() -> None:
    payload = json.dumps(
        {
            "category": "duplicate",
            "confidence": 0.97,
            "reasoning": "Looks the same as issue #77.",
            "duplicate_of": 77,
        }
    )
    classifier = IssueClassifier("test", client=_FakeClient(payload))
    result = classifier.classify(
        title="Same bug",
        body="Same error",
        similar_issues=[SimilarIssue(number=12, title="Different issue", html_url="")],
    )
    assert result.category == "needs-triage"


def test_classifier_rejects_duplicate_without_duplicate_of() -> None:
    payload = json.dumps(
        {
            "category": "duplicate",
            "confidence": 0.95,
            "reasoning": "Looks duplicated.",
            "duplicate_of": None,
        }
    )
    classifier = IssueClassifier("test", client=_FakeClient(payload))
    result = classifier.classify(
        title="Duplicate issue",
        body="body",
        similar_issues=[SimilarIssue(number=3, title="original", html_url="")],
    )
    assert result.category == "needs-triage"
