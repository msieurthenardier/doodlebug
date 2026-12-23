"""The dataclasses the stages share. They live here, apart from the stages, so no stage module
imports another in a circle."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from doodlebug import background as bg_mod
from doodlebug import semantic
from doodlebug.config import Config
from doodlebug.discover import Discovery, FoundTest
from doodlebug.git import Repo
from doodlebug.pipeline.notes import Note

BackgroundHook = Callable[[bg_mod.Request], bg_mod.Info | None]


@dataclass
class Prepared:
    repo: Repo
    config: Config
    rev: str | None
    scope: str  # the effective scope
    tests: list[FoundTest]  # in scope, blobs present
    all_ids: list[str]  # every discovered test, any scope
    discovery: Discovery
    skipped_tests: int
    skipped_members: int
    notes_scope: list[Note]


@dataclass
class VectorState:
    """What the cache holds for the tests in scope under the configured model."""

    spec: semantic.VectorSpec
    key: int | None
    done: set  # (blob, path) members with all their vectors
    with_vectors: int
    without_vectors: int

    @property
    def state(self) -> str:
        if self.with_vectors == 0:
            return "none"
        return "complete" if self.without_vectors == 0 else "partial"


@dataclass
class Refreshed:
    blobs: int = 0
    chunks: int = 0
    seconds: float = 0.0
    too_big: int = 0  # units skipped because their estimated cost did not fit the budget


@dataclass
class Sem:
    """The semantic part of one query's answer."""

    notes: list[Note] = field(default_factory=list)  # fallback, partial, background, shape notes
    shape: str | None = None
    pieces: int | None = None
    scores: list[float | None] | None = None  # per test; None for a test without vectors
    best: list[tuple[str, int, int] | None] = field(default_factory=list)  # per test
    embedded: Refreshed = field(default_factory=Refreshed)
    background: bg_mod.Info | None = None
    load_error: str | None = None  # the model could not be loaded: what the loader said
