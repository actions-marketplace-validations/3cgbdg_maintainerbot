from __future__ import annotations

import httpx
import pytest
import respx

from github_client import BOT_COMMENT_MARKER, GitHubAPIError, GitHubClient


def test_add_label_posts_expected_payload() -> None:
    client = GitHubClient("token")
    with respx.mock(base_url="https://api.github.com") as mock:
        route = mock.post("/repos/o/r/issues/1/labels").mock(
            return_value=httpx.Response(200, json=[{"name": "bug"}])
        )
        client.add_label("o", "r", 1, "bug")
        assert route.called
        assert route.calls.last.request.content == b'{"labels":["bug"]}'
    client.close()


def test_post_comment_includes_marker() -> None:
    client = GitHubClient("token")
    with respx.mock(base_url="https://api.github.com") as mock:
        route = mock.post("/repos/o/r/issues/2/comments").mock(
            return_value=httpx.Response(201, json={})
        )
        client.post_comment("o", "r", 2, "Hello")
        assert route.called
        assert BOT_COMMENT_MARKER.encode() in route.calls.last.request.content
    client.close()


def test_check_bot_already_commented_true() -> None:
    client = GitHubClient("token")
    with respx.mock(base_url="https://api.github.com") as mock:
        mock.get("/repos/o/r/issues/2/comments").mock(
            return_value=httpx.Response(200, json=[{"body": f"Hi\n{BOT_COMMENT_MARKER}"}])
        )
        assert client.check_bot_already_commented("o", "r", 2) is True
    client.close()


def test_search_retries_and_honors_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr("github_client.time.sleep", lambda seconds: sleeps.append(seconds))

    client = GitHubClient("token")
    with respx.mock(base_url="https://api.github.com") as mock:
        mock.get("/search/issues").mock(
            side_effect=[
                httpx.Response(429, headers={"Retry-After": "2"}),
                httpx.Response(
                    200,
                    json={"items": [{"number": 10, "title": "similar", "html_url": "url"}]},
                ),
            ]
        )
        results = client.search_similar_issues("o", "r", "startup crash", current_issue_number=99)
        assert len(results) == 1
        assert results[0].number == 10
    client.close()
    assert sleeps and sleeps[0] == 2.0


def test_timeout_raises_github_api_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("github_client.time.sleep", lambda seconds: None)
    client = GitHubClient("token")
    with respx.mock(base_url="https://api.github.com") as mock:
        mock.get("/search/issues").mock(side_effect=httpx.ReadTimeout("timeout"))
        with pytest.raises(GitHubAPIError):
            client.search_similar_issues("o", "r", "timeout", current_issue_number=1)
    client.close()
