"""Comment templates for issue categories."""

from __future__ import annotations


def build_reply(category: str, duplicate_of: int | None = None) -> str | None:
    if category == "bug":
        return (
            "Thanks for reporting this bug. It has been labeled and a maintainer "
            "will take a look."
        )
    if category == "question":
        return (
            "This looks like a question rather than a bug report. A maintainer "
            "will follow up, but you might also find help in the project's "
            "documentation or discussions."
        )
    if category == "duplicate" and duplicate_of is not None:
        return (
            f"This issue appears to be a duplicate of #{duplicate_of}. "
            "Please follow that issue for updates."
        )
    return None
