"""Expected, user-facing failures. Anything else that escapes is a bug and shows a traceback."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


# The two signals a training run is interrupted by (Flight 5, DD8). Both derive from
# BaseException, so no `except Exception` or out-of-memory retry on the way swallows them.
class FitDropped(BaseException):
    """The machine became busy during a fit: the fit is dropped and restarted from the base."""


class TrainingStopped(BaseException):
    """A background training ran past its time limit."""


class DoodlebugError(Exception):
    """Base for failures the CLI reports as a JSON error and exit code 2.

    ``detail`` is optional structured data the CLI prints next to ``error``."""

    def __init__(self, message: str = "", *, detail: Mapping[str, Any] | None = None) -> None:
        super().__init__(message)
        self.detail: dict[str, Any] = dict(detail or {})


class UsageError(DoodlebugError):
    """A bad argument, budget or option value."""


class ConfigError(DoodlebugError):
    """The project configuration is missing or invalid."""


class GitError(DoodlebugError):
    """A git command failed."""


class NotAvailableOffline(GitError):
    """A git object is not in the local object store; doodlebug never fetches."""


class RecordError(DoodlebugError):
    """A results record is invalid, unreadable, or cannot take the requested attempt."""
