"""The one error type: every refusal carries a stable code a caller can branch on."""

from __future__ import annotations

from typing import Any

CODES = (
    "no-source",
    "ambiguous",
    "malformed",
    "bad-version",
    "drift",
    "downgrade",
    "stale",
    "dirty",
    "symlink",
    "tag-exists",
    "write-failed",
    "git-failed",
    "no-dependency",
    "not-newer",
    "unreachable",
    "unlisted",
    "tag-uncommitted",
)


class AutoversionerError(Exception):
    """A refusal. ``code`` is one of :data:`CODES`; ``path`` is repository-relative when known."""

    def __init__(self, code: str, message: str, path: str | None = None, details: tuple[Any, ...] = ()) -> None:
        super().__init__(message)
        if code not in CODES:
            raise ValueError(f"unknown error code {code!r}")
        self.code = code
        self.message = message
        self.path = path
        self.details = details

    def to_dict(self) -> dict[str, Any]:
        error: dict[str, Any] = {"code": self.code, "message": self.message, "path": self.path}
        if self.details:
            error["details"] = [d.to_dict() if hasattr(d, "to_dict") else d for d in self.details]
        return {"error": error}

    def __str__(self) -> str:
        where = f" ({self.path})" if self.path else ""
        return f"{self.code}: {self.message}{where}"
