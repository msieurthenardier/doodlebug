"""The ``doodlebug`` command line: ``query``, ``index``, ``status``, ``record``, ``tag``, ``init``,
``mcp``, ``begin``, ``measure``, ``train`` and ``model fetch``.

Every command prints one JSON object on stdout and nothing on stderr when it succeeds (the model
libraries' warnings, logging and progress bars are silenced for the CLI's own process). An error is
a JSON object with ``error`` on stdout, one line on stderr, and exit code 2. The CLI blocks the
network for its own process, except in ``model fetch``; the library never does.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import signal
import sys
import time
import warnings
from datetime import UTC, datetime

from doodlebug import (
    __version__,
    background,
    engine,
    git,
    junit,
    mapping,
    measure,
    measure_html,
    models,
    report,
    results,
    runstate,
    scaffold,
    semantic,
    train,
)
from doodlebug import config as config_mod
from doodlebug.errors import DoodlebugError, UsageError
from doodlebug.guard import offline_guard
from doodlebug.render import render_json

_MCP_MODULES = ("mcp", "mcp_types", "anyio", "pydantic")  # a missing one means no `mcp` extra


def _common(p: argparse.ArgumentParser, rev: bool = True) -> None:
    p.add_argument(
        "--repo", default=".", metavar="PATH", help="repository (default: the current directory)"
    )
    p.add_argument(
        "--config", metavar="PATH", help="config file (default: doodlebug.toml at the repo root)"
    )
    if rev:
        p.add_argument(
            "--rev",
            metavar="TREE-ISH",
            help="read this commit, tag or tree instead of the working tree",
        )
        p.add_argument(
            "--all", action="store_true", help="rank every test, not only the expensive ones"
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="doodlebug",
        description="Search a project's tests: ranked tests for a query, as JSON within a budget.",
    )
    parser.add_argument("--version", action="version", version=f"doodlebug {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    q = sub.add_parser("query", help="rank the tests for a query")
    q.add_argument(
        "text", metavar="TEXT", help="words, identifiers, paths or diff text; - reads stdin"
    )
    q.add_argument(
        "--budget", metavar="N|P%", help="tests to return: a count or a percentage (default 20)"
    )
    q.add_argument("--compact", action="store_true", help="only id, rank and score per test")
    q.add_argument(
        "--shape",
        choices=("a", "b"),
        type=str.lower,
        help="diff-shaped text: b = one query per changed file (default), a = one query",
    )
    q.add_argument(
        "--keyword-only", action="store_true", help="rank on keywords only; do not load the model"
    )
    q.add_argument(
        "--refresh-budget",
        metavar="SECONDS",
        help="seconds a query may spend embedding new tests (default 3; 0 = none)",
    )
    _common(q)

    i = sub.add_parser("index", help="prewarm the keyword cache and the vectors for the tests")
    i.add_argument("--keyword-only", action="store_true", help="skip the vectors")
    i.add_argument("--background", metavar="STATE", help=argparse.SUPPRESS)  # the detached child
    _common(i)

    s = sub.add_parser("status", help="what is indexed for the tests in scope (read-only)")
    _common(s)

    r = sub.add_parser(
        "record",
        help="record a test run's results (JUnit XML) as a results record",
        description=(
            "Read JUnit XML (untrusted: no DOCTYPE, capped sizes), map each test case to a test "
            "id by unique path suffix at the tested state (the --state file from `begin`, else the "
            "working tree now, or the --commit tree when that is not HEAD), and merge the run "
            "(which tests ran, and the failures) into its record file (one JSON file per run; a "
            "run with no failures is recorded too). Offline; never opens the cache or the model."
        ),
    )
    r.add_argument("junit", nargs="+", metavar="JUNIT", help="JUnit XML files; - reads stdin once")
    r.add_argument(
        "--key",
        metavar="pr:N|branch:NAME|commit:SHA",
        help="what the run belongs to (default: branch:<current branch>, or commit:<--commit> "
        "when HEAD is detached or --commit is not HEAD)",
    )
    r.add_argument(
        "--run-id",
        metavar="ID",
        help="the run's id (default: a UTC time and 8 random hex characters, one file per call)",
    )
    r.add_argument(
        "--attempt", type=int, metavar="N", help="re-run attempt number (default: the next one)"
    )
    r.add_argument("--url", metavar="URL", help="the run's web address")
    r.add_argument(
        "--label",
        metavar="TEXT",
        help="which run this is, e.g. agent:developer (default: $DOODLEBUG_RUN_LABEL, else `ci` "
        "when $CI is set; at most 64 of A-Z a-z 0-9 . _ : / -)",
    )
    r.add_argument(
        "--selection",
        metavar="ARG",
        action="append",
        help="a test-selection argument of the run to store (repeat; at most 32, 200 characters "
        "each, scanned for secrets; default: none)",
    )
    r.add_argument(
        "--commit", metavar="REV", help="the commit under test (default HEAD, or the state's)"
    )
    r.add_argument(
        "--state",
        metavar="FILE",
        help="the state file `dbug begin` wrote before the run (else it is captured now)",
    )
    r.add_argument(
        "--complete",
        action="store_true",
        help=(
            "each test file listed in the input ran whole (nothing deselected): only then can "
            "the run's passes confirm a flake"
        ),
    )
    r.add_argument(
        "--tested-commit", metavar="REV", help="the commit the tests ran on, if it is another one"
    )
    r.add_argument("--target", metavar="BRANCH", help="the branch the change merges into")
    r.add_argument("--out", metavar="DIR", help="results directory (default: [results] dir)")
    _common(r, rev=False)

    b = sub.add_parser(
        "begin",
        help="capture the state a test run is about to test (before the run)",
        description=(
            "Fingerprint the working tree (uncommitted and untracked, not-ignored files "
            "included), store the change against the merge base with --target (or HEAD), and the "
            "discovered test set, in the state file; `dbug record --state FILE` uses it. Never "
            "writes into the repository's .git or working tree; use one state file per run, "
            "outside the repository."
        ),
    )
    b.add_argument("--out-state", required=True, metavar="FILE", help="the state file to write")
    b.add_argument("--target", metavar="BRANCH", help="the branch the change merges into")
    b.add_argument("--out", metavar="DIR", help="results directory (default: [results] dir)")
    b.add_argument(
        "--junit",
        action="append",
        default=[],
        metavar="PATH",
        help="a JUnit file the run will write, kept out of the state (repeat; as given to record)",
    )
    _common(b, rev=False)

    t = sub.add_parser(
        "tag",
        help="triage a failure in a results record",
        description=(
            "Set the tag of the test entries with id TEST in the record file RECORD (TEST - means "
            "the entries with no id; name one with --case, --class or --file). Needs no config or "
            "repository. A value that starts with - must use the = form (--case=-x); --case= "
            "with no value means 'is null'."
        ),
    )
    t.add_argument("record", metavar="RECORD", help="a results record file")
    t.add_argument("test", metavar="TEST", help="the entries' test id; - for entries with none")
    t.add_argument(
        "--as",
        required=True,
        dest="as_",
        metavar="TAG",
        help="real, flaky, broken_base, infra or unknown",
    )
    t.add_argument("--reason", metavar="TEXT", help="one line; kept when the tag is unchanged")
    t.add_argument("--case", default=results.ANY, metavar="NAME", help="narrow on the case")
    t.add_argument(
        "--class", default=results.ANY, dest="class_", metavar="NAME", help="narrow on the class"
    )
    t.add_argument("--file", default=results.ANY, metavar="PATH", help="narrow on the file")
    t.add_argument(
        "--broken-by", metavar="COMMIT", help="with --as real: the main commit that broke it"
    )

    m = sub.add_parser("model", help="the embedding model")
    msub = m.add_subparsers(dest="model_command", metavar="COMMAND")
    f = msub.add_parser(
        "fetch", help="download the pinned model (the only command that uses the net)"
    )
    _common(f, rev=False)

    c = sub.add_parser("mcp", help="serve the query and status tools over MCP (stdio)")
    _common(c, rev=False)

    ms = sub.add_parser(
        "measure",
        help="score the search on the results records' failures (read-only; may embed tests)",
        description=(
            "Rank each failing test of the results records' cases with the stock search and the "
            "keyword search, at the case's own tree, and print the doodlebug.measure/1 report. "
            "Needs a doodlebug.toml. It writes nothing into the repository; indexing writes the "
            "per-user cache and may load the model."
        ),
    )
    ms.add_argument(
        "--all", action="store_true", help="rank every test, not only the expensive ones"
    )
    ms.add_argument("--keyword-only", action="store_true", help="skip the stock (fused) ranker")
    ms.add_argument(
        "--max-cases",
        type=int,
        default=measure.MAX_CASES,
        metavar="N",
        help=f"most cases to rank, by whole keys, newest first (default {measure.MAX_CASES})",
    )
    ms.add_argument(
        "--until",
        metavar="TIME",
        help="rank only records created at or before TIME (UTC): YYYY-MM-DD or "
        "YYYY-MM-DDTHH:MM:SSZ",
    )
    ms.add_argument(
        "--model",
        metavar="REV",
        help="also rank with this trained model (a revision or a prefix of 8 or more "
        "characters) as a third ranker, `trained`",
    )
    ms.add_argument(
        "--html",
        metavar="FILE",
        help="also write the report as one self-contained page (not inside the repository "
        "unless a .gitignore rule covers the path)",
    )
    _common(ms, rev=False)

    tr = sub.add_parser(
        "train",
        help="train a model on the results records and compare it with stock (writes the cache)",
        description=(
            "Build training examples from the results records, train a comparison model on the "
            "older records and score it against the stock and keyword searches on the newer, "
            "train the model that ships on every record when there are at least 20 examples, and "
            "print the doodlebug.train/1 report. Needs a doodlebug.toml and the semantic extra. "
            "It writes models and vectors into the per-user cache, never into the repository, "
            "and runs in the foreground (minutes on a GPU, much longer on a CPU)."
        ),
    )
    tr.add_argument(
        "--all", action="store_true", help="rank every test, not only the expensive ones"
    )
    tr.add_argument(
        "--until",
        metavar="TIME",
        help="use only records created at or before TIME (UTC): YYYY-MM-DD or YYYY-MM-DDTHH:MM:SSZ",
    )
    tr.add_argument(
        "--device",
        choices=train.DEVICES,
        default="auto",
        help="train on this device (default auto: CUDA when torch has it, else the CPU)",
    )
    tr.add_argument(
        "--html",
        metavar="FILE",
        help="also write the comparison as one self-contained page (not inside the repository "
        "unless a .gitignore rule covers the path)",
    )
    _common(tr, rev=False)

    n = sub.add_parser(
        "init", help="write an annotated example doodlebug.toml (--print: just show it)"
    )
    n.add_argument(
        "--print", action="store_true", dest="print_only", help="print it, write nothing"
    )
    _common(n, rev=False)
    return parser


def _dump(obj: dict) -> None:
    sys.stdout.write(render_json(obj) + "\n")


def _config_for(args: argparse.Namespace, repo: git.Repo, notes: list[str]) -> config_mod.Config:
    explicit = config_mod.explicit_path(args.config)
    if explicit is None and (repo.bare or not (repo.root / config_mod.CONFIG_NAME).is_file()):
        notes.append("no doodlebug.toml; every case is unmapped")
        return config_mod.Config()
    cfg = config_mod.load(config_mod.locate(repo, args.config))
    if not cfg.tests:
        notes.append("the config names no tests; every case is unmapped")
    return cfg


def _artifacts(repo: git.Repo, paths: list[str]) -> list[str]:
    """Run output named on the command line, as repository-relative paths (those inside it)."""
    root = os.path.realpath(repo.root)
    out = []
    for p in paths:
        if p == "-":
            continue
        full = os.path.realpath(p)
        if full.startswith(root + os.sep):
            out.append(os.path.relpath(full, root).replace(os.sep, "/"))
    return out


@contextlib.contextmanager
def _terminate_cleanly():
    """SIGTERM and SIGINT raise SystemExit, so temporary directories are removed."""

    def handler(signum, frame):
        raise SystemExit(128 + signum)

    saved = {}
    try:
        for sig in (signal.SIGTERM, signal.SIGINT):
            saved[sig] = signal.signal(sig, handler)
    except ValueError:  # not the main thread
        saved = {}
    try:
        yield
    finally:
        for sig, old in saved.items():
            signal.signal(sig, old)


def _begin(args: argparse.Namespace) -> dict:
    repo = git.open_repo(args.repo)
    if repo.bare:
        raise UsageError("a bare repository has no working tree to capture")
    notes: list[str] = []
    cfg = _config_for(args, repo, notes)
    directory = results.results_dir(repo, cfg, args.out)
    forbid = [repo.root, directory]
    runstate.check_out_path(args.out_state, forbid)
    target, source, target_note = runstate.resolve_target(repo, cfg, args.target)
    notes.append(
        target_note
        or "no target: no --target, [results] target or origin/HEAD; the change is against HEAD"
    )
    with _terminate_cleanly():
        state = runstate.capture(
            repo,
            cfg,
            results_rel=results.rel_in_repo(repo, directory),
            target=target,
            target_source=source,
            diff=cfg.results_diff,
            captured="begin",
            artifacts=_artifacts(repo, args.junit),
        )
    path = runstate.write_state(args.out_state, state, forbid=forbid)
    left_out = (
        [f"{state.excluded} file{'s' * (state.excluded != 1)} left out by [results] exclude"]
        if state.excluded > 0
        else []
    )
    return {
        "path": str(path),
        "fingerprint": state.fingerprint,
        "dirty": state.dirty,
        "captured": state.captured,
        "against": state.against,
        "tests": len(state.tests),
        "change": {
            "bytes": state.bytes,
            "files": state.files,
            "withheld": state.withheld,
            "cut": state.cut,
            "truncated": state.truncated,
            "withheld_by": dict(state.withheld_by),
            "withheld_kinds": dict(state.withheld_kinds),
            "manifest_bytes": len(state.manifest.encode("ascii")) if state.manifest else 0,
            **({"excluded": state.excluded} if state.excluded > 0 else {}),
        },
        "seconds": state.seconds,
        "notes": [*notes, *state.notes, *left_out],
    }


def _state_for(
    args: argparse.Namespace,
    repo: git.Repo,
    cfg: config_mod.Config,
    directory,
    artifacts: list[str],
    notes: list[str],
) -> runstate.RunState:
    """The state the run is recorded against: the state file's when it is good and agrees with
    the command line, else a fresh capture (with a note giving the reason)."""
    explicit = results.resolve_rev(repo, args.commit, "commit") if args.commit else None
    if args.state:
        state, reason = runstate.read_state(args.state)
        extra: list[str] = []
        if state is not None:
            state, extra = runstate.check_state(repo, state)
            reason = extra[0] if state is None else None
        if state is not None and explicit is not None and explicit != state.commit:
            reason, state = "--commit names another commit than the state", None
        elif state is not None and args.target is not None and args.target != state.target:
            reason, state = "--target differs from the state's", None
        if state is not None:
            notes.extend(extra)
            return state
        notes.append(f"the state file was not used ({reason}); the state is captured now")
    commit_id = explicit or results.resolve_rev(repo, "HEAD", "commit")
    return results.capture_state(
        repo, cfg, commit_id, directory=directory, target=args.target, artifacts=artifacts
    )


def _record(args: argparse.Namespace) -> dict:
    started = time.monotonic()
    parsed = junit.read(args.junit)
    repo = git.open_repo(args.repo)
    notes = list(parsed.notes)
    label, label_notes = results.resolve_label(args.label)
    notes.extend(label_notes)
    cfg = _config_for(args, repo, notes)
    directory = results.results_dir(repo, cfg, args.out)
    artifacts = _artifacts(repo, args.junit)
    state = _state_for(args, repo, cfg, directory, artifacts, notes)
    mapper, count_ambiguous = mapping.mapper_for(state.tests)
    universe = mapping.universe_for(state.tests) if state.tests else None

    summary = results.record_run(
        parsed.executions,
        repo=repo,
        config=cfg,
        key=args.key,
        run_id=args.run_id,
        url=args.url,
        label=label,
        selection=args.selection,
        attempt=args.attempt,
        commit=args.commit or "HEAD",
        tested_commit=args.tested_commit,
        target=args.target,
        out=args.out,
        source="junit",
        files=parsed.files,
        digest=parsed.digest,
        mapper=mapper,
        universe=universe,
        notes=notes,
        state=state,
        artifacts=artifacts,
        complete=True if args.complete else None,
    )
    counts = summary["counts"]
    cases, unmapped = counts.get("cases"), counts.get("unmapped")
    summary["mapped"] = cases - unmapped if cases is not None and unmapped is not None else None
    summary["unmapped"] = unmapped
    merged = summary["written"]  # a no-op, or input with no test cases, is not written
    summary["ambiguous"] = count_ambiguous() if merged else None
    if merged and cases and summary["mapped"] * 2 < cases:
        summary["notes"].append(
            f"only {summary['mapped']} of {cases} tests mapped to a test id: often a wrong "
            "checkout, or jest-junit without addFileAttribute"
        )
    summary["seconds"] = round(time.monotonic() - started, 3)
    return summary


def _tag(args: argparse.Namespace) -> dict:
    def narrow(v):  # an omitted option matches anything; an empty one means "is null"
        return None if v == "" else v

    rec = results.read(args.record)
    notes: list[str] = []
    test = None if args.test == "-" else args.test
    new, tagged = results.tag(
        rec,
        test,
        as_=args.as_,
        reason=args.reason,
        broken_by=args.broken_by,
        class_=narrow(args.class_),
        case=narrow(args.case),
        file=narrow(args.file),
        notes=notes,
    )
    results.write(new, args.record)
    unverified = sum(1 for e in tagged if e.tag == "flaky" and results.verified(e) is False)
    if unverified:
        notes.append(
            f"{unverified} flaky tags are claimed, not verified: no attempt recorded both a "
            "failure and a pass"
        )
    return {
        "schema": results.schema_of(new),
        "path": str(args.record),
        "tagged": [results.entry_to_json(e) for e in tagged],
        "notes": notes,
    }


def _run(args: argparse.Namespace) -> int:
    scope = "all" if getattr(args, "all", False) else None
    if args.command == "query":
        background.env_switch()  # a bad DOODLEBUG_AUTO_INDEX fails here, any flags
        text = sys.stdin.buffer.read().decode("utf-8", "replace") if args.text == "-" else args.text
        result = engine.search(
            text,
            repo=args.repo,
            config=args.config,
            rev=args.rev,
            budget=args.budget,
            scope=scope,
            shape=args.shape,
            compact=args.compact,
            keyword_only=args.keyword_only,
            refresh_budget=args.refresh_budget,
            background=background.start,
        )
        _dump(result.to_dict())
    elif args.command == "index":

        def build() -> dict:  # `index` never starts a build itself: no hook, no recursion
            return engine.index(
                repo=args.repo,
                config=args.config,
                rev=args.rev,
                scope=scope,
                keyword_only=args.keyword_only,
                background=bool(args.background),
            )

        if args.background:
            return background.run_child(args.background, build, _dump)
        _dump(build())
    elif args.command == "status":
        _dump(report.status(repo=args.repo, config=args.config, rev=args.rev, scope=scope))
    elif args.command == "measure":
        repo = git.open_repo(args.repo)
        page = results.check_page_path(repo, args.html) if args.html else None
        until = measure.parse_until(args.until) if args.until is not None else None
        cfg = config_mod.load(config_mod.locate(repo, args.config))
        target, target_source, target_note = runstate.resolve_target(repo, cfg, None)
        model_kw: dict = {}
        if args.model is not None:
            if args.keyword_only:
                raise UsageError("--model needs vectors: it cannot be combined with --keyword-only")
            m_repo, m_rev, m_meta = models.resolve(repo, args.model)
            model_kw = {"trained": (m_repo, m_rev), "trained_meta": m_meta}
            if "compare" in (m_meta.get("sides") or [m_meta.get("side")]):
                model_kw["score_side"] = "eval"
        report_ = measure.measure(
            repo,
            cfg,
            scope=scope,
            keyword_only=args.keyword_only,
            max_cases=args.max_cases,
            target=target,
            target_source=target_source,
            target_note=target_note,
            until=until,
            **model_kw,
        )
        if args.model is not None:
            m_digest = m_meta.get("cases_digest")
            if model_kw.get("score_side") == "eval":
                if m_digest and m_digest != report_["cases_digest"]:
                    report_["notes"].append(
                        "the records changed since this model was trained; its train side may "
                        "now be scored"
                    )
            elif not m_meta.get("side") and not m_meta.get("sides"):
                report_["notes"].append(
                    "this model's meta names no side: every case is scored, trained-on cases "
                    "included"
                )
        failure = None
        if page is not None:
            try:
                text = measure_html.render_html(
                    report_,
                    project=repo.root.name,
                    generated=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                )
                report_["run"]["html"] = str(results.write_page(page, text))
            except (OSError, ValueError) as exc:
                failure = UsageError(f"--html: could not write {page}: {exc}")
        _dump(report_)  # the JSON is always printed, so a long ranking is never lost
        if failure is not None:  # stdout stays the one report; the failure goes to stderr
            print(f"doodlebug: error: {failure}", file=sys.stderr)
            return 2
    elif args.command == "train":
        repo = git.open_repo(args.repo)
        page = results.check_page_path(repo, args.html) if args.html else None
        until = measure.parse_until(args.until) if args.until is not None else None
        cfg = config_mod.load(config_mod.locate(repo, args.config))
        target, target_source, target_note = runstate.resolve_target(repo, cfg, None)
        out = train.train(
            repo,
            cfg,
            target=target,
            target_source=target_source,
            target_note=target_note,
            scope=scope,
            until=until,
            device=args.device,
        )
        failure = None
        if page is not None:
            try:
                text = measure_html.render_html(
                    out["comparison"],
                    project=repo.root.name,
                    generated=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    training=out["training"],
                )
                out["html"] = str(results.write_page(page, text))
            except (OSError, ValueError) as exc:
                failure = UsageError(f"--html: could not write {page}: {exc}")
        _dump(out)
        if failure is not None:
            print(f"doodlebug: error: {failure}", file=sys.stderr)
            return 2
    elif args.command == "record":
        _dump(_record(args))
    elif args.command == "begin":
        _dump(_begin(args))
    elif args.command == "tag":
        _dump(_tag(args))
    elif args.command == "model":
        repo, revision = engine.model_pin(args.repo, args.config)
        _dump(semantic.fetch(repo, revision))
    elif args.command == "mcp":
        background.env_switch()  # a bad DOODLEBUG_AUTO_INDEX fails here, before the import
        try:
            from doodlebug import mcp_server
        except ModuleNotFoundError as exc:
            root = (exc.name or "").partition(".")[0]
            if root not in _MCP_MODULES:
                raise
            raise UsageError("the mcp extra is not installed: install doodlebug[mcp]") from exc
        mcp_server.serve(args.repo, args.config)
    elif args.command == "init":
        if args.print_only:
            sys.stdout.write(scaffold.example(entries_active=True))
            return 0
        _dump(scaffold.init(git.open_repo(args.repo)))
    return 0


@contextlib.contextmanager
def _quiet_libraries():
    """Silence transformers, huggingface_hub and tokenizers for this process, then restore."""
    env = {
        "TRANSFORMERS_VERBOSITY": "error",
        "HF_HUB_DISABLE_PROGRESS_BARS": "1",
        "TOKENIZERS_PARALLELISM": "false",
    }
    saved = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help(sys.stdout)
        return 0
    if args.command == "model" and args.model_command is None:
        parser.parse_args(["model", "--help"])
    # The guard wraps every command except `model fetch`, the one that may use the network.
    guard = contextlib.nullcontext() if args.command == "model" else offline_guard()
    with guard, _quiet_libraries():
        try:
            return _run(args)
        except DoodlebugError as exc:
            _dump({**exc.detail, "error": str(exc)})
            print(f"doodlebug: error: {exc}", file=sys.stderr)
            return 2


if __name__ == "__main__":
    raise SystemExit(main())
