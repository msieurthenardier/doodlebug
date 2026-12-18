"""Test infrastructure: record each pytest session of this repository as a results record.

The state is captured at session start and the record written at session end, through the same
library calls `dbug begin` and `dbug record` use. It is never package code: nothing under `src/`
knows this layout. Every failure here is one stderr line; the exit status is never changed.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from doodlebug import config as config_mod
from doodlebug import git, mapping, results, runstate

OUTCOMES = {"passed": "passed", "failed": "failed", "skipped": "skipped"}


def execution(nodeid: str, when: str, outcome: str, duration: float) -> results.Execution | None:
    """One pytest report as an Execution, or None when it says nothing (a passing setup or
    teardown). A failed setup or teardown is an error; a skip at setup is a skip."""
    if when == "call":
        mapped = OUTCOMES.get(outcome)
    elif outcome == "failed":
        mapped = "error"
    elif outcome == "skipped" and when == "setup":
        mapped = "skipped"
    else:
        mapped = None
    if mapped is None:
        return None
    base, bracket, param = nodeid.partition("[")
    path, *parts = base.split("::")
    if not parts:
        return None
    name = parts[-1] + bracket + param
    classname = "::".join(parts[:-1]) or None
    return results.Execution(classname, name, path, mapped, duration)


class Recorder:
    def __init__(self, root: Path | str, *, collect_only: bool = False, env=None) -> None:
        self.root = Path(root)
        env = os.environ if env is None else env
        self.on = env.get("DOODLEBUG_RECORD") != "0" and not collect_only
        self.state: runstate.RunState | None = None
        self.repo: git.Repo | None = None
        self.config: config_mod.Config | None = None
        self.executions: list[results.Execution] = []
        self.deselected: list[results.Execution] = []
        self.complete: bool | None = True

    def _skip(self, reason: object) -> None:
        self.on = False
        line = " ".join(str(reason).split())
        print(f"doodlebug: recording skipped: {line}", file=sys.stderr)

    def start(self) -> None:
        if not self.on:
            return
        try:
            self.repo = git.open_repo(self.root)
            self.config = config_mod.load(self.root / config_mod.CONFIG_NAME)
            directory = results.results_dir(self.repo, self.config, None)
            self.state = runstate.capture(
                self.repo,
                self.config,
                results_rel=results.rel_in_repo(self.repo, directory),
                diff=self.config.results_diff,
                captured="begin",
            )
        except Exception as exc:  # noqa: BLE001 - recording must never break the run
            self._skip(exc)

    def report(self, nodeid: str, when: str, outcome: str, duration: float) -> None:
        if not self.on:
            return
        x = execution(nodeid, when, outcome, duration)
        if x is not None:
            self.executions.append(x)

    def deselect(self, nodeids: list[str]) -> None:
        """Cases the selection (-k, -m, --deselect, --lf) left out: their files ran partially."""
        for nodeid in nodeids:
            x = execution(nodeid, "call", "skipped", 0.0)
            if x is not None:
                self.deselected.append(x)

    def selection(self, args: list[str], stopped: bool) -> None:
        """Whether each file that ran ran whole. A node-id argument (`file::test`) leaves the rest
        of the file uncollected and a stopped session (-x, interrupt) leaves cases unrun; neither
        can be told per file, so the session is not complete (None)."""
        if stopped or any("::" in a for a in args):
            self.complete = None

    def finish(self) -> None:
        if not self.on or self.state is None or self.repo is None:
            return
        if not self.executions:
            return
        try:
            mapper, _ = mapping.mapper_for(self.state.tests)
            summary = results.record_run(
                self.executions,
                repo=self.repo,
                config=self.config,
                state=self.state,
                mapper=mapper,
                universe=mapping.universe_for(self.state.tests) if self.state.tests else None,
                source="library",
                complete=self.complete,
                partial=self.deselected,
            )
        except Exception as exc:  # noqa: BLE001
            self._skip(exc)
            return
        if summary["written"]:
            where = os.path.relpath(summary["path"], self.root)
            print(
                f"doodlebug: recorded {where} ({len(self.executions)} executions)", file=sys.stderr
            )
