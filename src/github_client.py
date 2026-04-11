"""GitHub API client helpers for MaintainerBot."""

from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import Any

import httpx


BOT_COMMENT_MARKER = "<!-- maintainerbot -->"


@dataclass(frozen=True)
class SimilarIssue:
    number: int
    title: str
    html_url: str


class GitHubAPIError(RuntimeError):
    """Raised when GitHub API requests fail after retries."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable


class GitHubClient:
    """Thin API wrapper for issue labels/comments/search operations."""

    def __init__(
        self,
        token: str,
        *,
        base_url: str = "https://api.github.com",
        timeout_seconds: float = 10.0,
        retries: int = 3,
    ) -> None:
        self._retries = retries
        self._client = httpx.Client(
            base_url=base_url,
            timeout=httpx.Timeout(timeout_seconds),
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "maintainerbot",
            },
        )

    def close(self) -> None:
        self._client.close()

    def add_label(self, owner: str, repo: str, issue_number: int, label: str) -> None:
        self._request(
            "POST",
            f"/repos/{owner}/{repo}/issues/{issue_number}/labels",
            json={"labels": [label]},
        )

    def post_comment(self, owner: str, repo: str, issue_number: int, body: str) -> None:
        comment_body = body if BOT_COMMENT_MARKER in body else f"{body}\n\n{BOT_COMMENT_MARKER}"
        self._request(
            "POST",
            f"/repos/{owner}/{repo}/issues/{issue_number}/comments",
            json={"body": comment_body},
        )

    def check_bot_already_commented(self, owner: str, repo: str, issue_number: int) -> bool:
        comments = self._request(
            "GET",
            f"/repos/{owner}/{repo}/issues/{issue_number}/comments",
            params={"per_page": 100},
        )
        for comment in comments:
            body = comment.get("body") or ""
            if BOT_COMMENT_MARKER in body:
                return True
        return False

    def search_similar_issues(
        self,
        owner: str,
        repo: str,
        title: str,
        current_issue_number: int,
        *,
        max_results: int = 10,
    ) -> list[SimilarIssue]:
        keywords = self._keywords_from_title(title)
        query = f"{keywords} repo:{owner}/{repo} is:issue is:open"
        payload = self._request(
            "GET",
            "/search/issues",
            params={"q": query, "per_page": max_results + 1},
        )

        items = payload.get("items", [])
        results: list[SimilarIssue] = []
        for item in items:
            number = int(item.get("number", 0))
            if number == current_issue_number:
                continue
            if item.get("pull_request"):
                continue
            results.append(
                SimilarIssue(
                    number=number,
                    title=(item.get("title") or "").strip(),
                    html_url=item.get("html_url") or "",
                )
            )
            if len(results) >= max_results:
                break
        return results

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        last_error: Exception | None = None

        for attempt in range(1, self._retries + 1):
            response: httpx.Response | None = None
            try:
                response = self._client.request(method, path, **kwargs)
                if response.status_code < 400:
                    if response.content:
                        return response.json()
                    return {}

                retryable = self._is_retryable_status(response.status_code)
                if retryable and attempt < self._retries:
                    self._sleep_before_retry(attempt, response.headers.get("Retry-After"))
                    continue

                body_preview = response.text[:200]
                raise GitHubAPIError(
                    f"GitHub API request failed: {response.status_code} {body_preview}",
                    status_code=response.status_code,
                    retryable=retryable,
                )
            except httpx.TimeoutException as exc:
                last_error = exc
                if attempt < self._retries:
                    self._sleep_before_retry(attempt, None)
                    continue
                raise GitHubAPIError(
                    "GitHub API request timed out.",
                    status_code=response.status_code if response else None,
                    retryable=True,
                ) from exc
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt < self._retries:
                    self._sleep_before_retry(attempt, None)
                    continue
                raise GitHubAPIError(
                    "GitHub API request failed with a network error.",
                    retryable=True,
                ) from exc

        raise GitHubAPIError(
            "GitHub API request failed after retries.",
            retryable=True,
        ) from last_error

    @staticmethod
    def _is_retryable_status(status_code: int) -> bool:
        return status_code in {403, 429} or 500 <= status_code <= 599

    @staticmethod
    def _parse_retry_after(raw_value: str | None) -> float | None:
        if not raw_value:
            return None
        try:
            parsed = float(raw_value)
        except ValueError:
            return None
        return max(0.0, parsed)

    def _sleep_before_retry(self, attempt: int, retry_after: str | None) -> None:
        retry_after_seconds = self._parse_retry_after(retry_after)
        if retry_after_seconds is not None:
            sleep_seconds = retry_after_seconds
        else:
            # Exponential backoff base + bounded jitter.
            sleep_seconds = (2 ** (attempt - 1)) + random.uniform(0, 0.5)
        time.sleep(sleep_seconds)

    @staticmethod
    def _keywords_from_title(title: str) -> str:
        pieces = []
        for token in title.split():
            cleaned = "".join(char for char in token if char.isalnum() or char in {"-", "_"})
            if len(cleaned) >= 3:
                pieces.append(cleaned)
            if len(pieces) >= 6:
                break
        if not pieces:
            return "issue"
        return " ".join(pieces)
