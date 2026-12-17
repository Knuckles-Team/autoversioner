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
)


class AutoversionerError(Exception):
    """A refusal. ``code`` is one of :data:`CODES`; ``path`` is repository-relative when known."""

    def __init__(self, code: str, message: str, path: str | None = None) -> None:
        super().__init__(message)
        if code not in CODES:
            raise ValueError(f"unknown error code {code!r}")
        self.code = code
        self.message = message
        self.path = path

    def to_dict(self) -> dict[str, Any]:
        return {"error": {"code": self.code, "message": self.message, "path": self.path}}

    def __str__(self) -> str:
        where = f" ({self.path})" if self.path else ""
        return f"{self.code}: {self.message}{where}"
