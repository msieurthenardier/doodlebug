"""Test infrastructure: record each pytest session of this repository as a results record.

The state is captured at session start and the record written at session end, through the same
library calls `dbug begin` and `dbug record` use. It is never package code: nothing under `src/`
knows this layout. Every failure here is one stderr line; the exit status is never changed.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from doodlebug import background, git, mapping, results, runstate
from doodlebug import config as config_mod

SWITCHES = ("--lf", "--ff", "--sw", "-x")
# Options known to take no value, so the token after them is a path, not their value.
NO_VALUE = frozenset(
    "-v -vv -vvv -q -qq -s -l -h --verbose --quiet --showlocals --co --collect-only --pdb "
    "--no-header --no-summary --strict-markers --strict-config --setup-show --trace --nf "
    "--new-first --stepwise --stepwise-skip --cache-clear".split()
)
_ABSOLUTE = re.compile(r"[/~\\]|[A-Za-z]:")


def _node(arg: str, root: Path, base: Path) -> str:
    """A test path (and its `::` suffix) as repository-relative text, `<outside>` unless the path
    exists under ``root`` when joined to ``base`` (pytest's invocation directory)."""
    path, sep, rest = arg.partition("::")
    try:
        full = Path(os.path.abspath(base / path))
        rel = full.relative_to(root).as_posix() if full.exists() else None
    except (ValueError, OSError):
        rel = None
    if rel is None or _ABSOLUTE.match(rel) or ".." in rel:
        return "<outside>"
    return rel + sep + rest


def selection_args(args: list[str], root: Path | str, cwd: Path | str | None = None) -> list[str]:
    """Only what chose the tests, from pytest's invocation arguments, by allowlist: positional
    test paths and `--deselect` nodes (repository-relative, `<outside>` unless they exist inside
    ``root``; ``cwd`` is where pytest was run), `-k` and `-m` text, `--maxfail N` (digits), and
    `--lf --ff --sw -x`. Every other option is dropped, with the value it may take (an unknown
    option drops a following token that is not an option). No environment value is read."""
    root = Path(root).resolve()
    base = Path(cwd) if cwd is not None else root
    out: list[str] = []
    rest = list(args)
    while rest:
        a = rest.pop(0)
        flag, eq, value = a.partition("=")
        if not a.startswith("-"):
            out.append(_node(a, root, base))
        elif a in SWITCHES:
            out.append(a)
        elif flag in ("-k", "-m", "--deselect", "--maxfail"):
            if not eq:
                value = rest.pop(0) if rest else ""
            if flag == "--maxfail":
                if value.isdigit():
                    out.extend([flag, value])
            elif flag == "--deselect":
                out.extend([flag, _node(value, root, base)])
            else:
                out.extend([flag, value])
        elif not eq and a not in NO_VALUE and not (len(a) > 2 and a[1] != "-"):
            if rest and not rest[0].startswith("-"):
                rest.pop(0)  # an unknown option may take a value: drop it too
    return out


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
        self.invoked: list[str] | None = None
        self.env = env
        self.collect_only = collect_only
        self.marker: Path | None = None

    def _skip(self, reason: object) -> None:
        self.on = False
        line = " ".join(str(reason).split())
        print(f"doodlebug: recording skipped: {line}", file=sys.stderr)

    def start(self) -> None:
        if not self.collect_only:  # recording off or not, a test run makes trainings wait
            self.marker = background.write_marker(f"{self.root.resolve()}\0{os.getpid()}")
        if not self.on:
            return
        try:
            self.repo = git.open_repo(self.root)
            self.config = config_mod.load(self.root / config_mod.CONFIG_NAME)
            directory = results.results_dir(self.repo, self.config, None)
            target, source, _ = runstate.resolve_target(self.repo, self.config, None)
            self.state = runstate.capture(
                self.repo,
                self.config,
                results_rel=results.rel_in_repo(self.repo, directory),
                target=target,
                target_source=source,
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

    def invocation(self, args: list[str], cwd: Path | str | None = None) -> None:
        """pytest's invocation arguments (and directory), kept only as the selection stored."""
        self.invoked = selection_args(args, self.root, cwd)

    def finish(self) -> None:
        background.remove_marker(self.marker)
        if not self.on or self.state is None or self.repo is None:
            return
        if not self.executions:
            return
        try:
            label, label_notes = results.resolve_label(None, self.env)
            for note in label_notes:
                print(f"doodlebug: {note}", file=sys.stderr)
            mapper, _ = mapping.mapper_for(self.state.tests)
            summary = results.record_run(
                self.executions,
                repo=self.repo,
                config=self.config,
                state=self.state,
                mapper=mapper,
                universe=mapping.universe_for(self.state.tests) if self.state.tests else None,
                source="library",
                label=label,
                selection=self.invoked,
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
