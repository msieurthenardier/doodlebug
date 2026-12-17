"""The ``doodlebug`` command line: ``query``, ``index``, ``status``, ``record``, ``tag``, ``init``,
``mcp`` and ``model fetch``.

Every command prints one JSON object on stdout and nothing on stderr when it succeeds (the model
libraries' warnings, logging and progress bars are silenced for the CLI's own process). An error is
a JSON object with ``error`` on stdout, one line on stderr, and exit code 2. The CLI blocks the
network for its own process, except in ``model fetch``; the library never does.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
import warnings

from doodlebug import (
    __version__,
    background,
    engine,
    git,
    junit,
    mapping,
    results,
    scaffold,
    semantic,
)
from doodlebug import config as config_mod
from doodlebug.errors import DoodlebugError, UsageError
from doodlebug.guard import offline_guard
from doodlebug.versions import RECORD_SCHEMA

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
        help="record the failures in JUnit XML as this CI run's results record",
        description=(
            "Read JUnit XML (untrusted: no DOCTYPE, capped sizes), map each test case to a test "
            "id by unique path suffix at the --commit tree, and merge the run's failures into "
            "its record file (one JSON file per run). Offline; never opens the cache or the model."
        ),
    )
    r.add_argument("junit", nargs="+", metavar="JUNIT", help="JUnit XML files; - reads stdin once")
    r.add_argument(
        "--key", required=True, metavar="pr:N|branch:NAME", help="what the run belongs to"
    )
    r.add_argument("--run-id", required=True, metavar="ID", help="the CI run's id")
    r.add_argument(
        "--attempt", type=int, metavar="N", help="re-run attempt number (default: the next one)"
    )
    r.add_argument("--url", metavar="URL", help="the run's web address")
    r.add_argument(
        "--commit", default="HEAD", metavar="REV", help="the commit under test (default HEAD)"
    )
    r.add_argument(
        "--tested-commit", metavar="REV", help="the commit the tests ran on, if it is another one"
    )
    r.add_argument("--target", metavar="BRANCH", help="the branch the change merges into")
    r.add_argument("--out", metavar="DIR", help="results directory (default: [results] dir)")
    _common(r, rev=False)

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

    n = sub.add_parser(
        "init", help="write an annotated example doodlebug.toml (--print: just show it)"
    )
    n.add_argument(
        "--print", action="store_true", dest="print_only", help="print it, write nothing"
    )
    _common(n, rev=False)
    return parser


def render_json(obj: dict) -> str:
    """The JSON text a command prints, without the final newline. The MCP tools return the same
    text as their content, so a tool and its command agree byte for byte."""
    return json.dumps(obj, indent=2)


def _dump(obj: dict) -> None:
    sys.stdout.write(render_json(obj) + "\n")


def _record(args: argparse.Namespace) -> dict:
    report = junit.read(args.junit)
    repo = git.open_repo(args.repo)
    notes = list(report.notes)
    explicit = config_mod.explicit_path(args.config)
    if explicit is None and (repo.bare or not (repo.root / config_mod.CONFIG_NAME).is_file()):
        cfg = config_mod.Config()
        notes.append("no doodlebug.toml; every case is unmapped")
    else:
        cfg = config_mod.load(config_mod.locate(repo, args.config))
        if not cfg.tests:
            notes.append("the config names no tests; every case is unmapped")
    if cfg.tests:
        mapper, count_ambiguous = mapping.lazy_mapper(repo, cfg, args.commit)
    else:  # nothing is named: discovery is not run
        mapper, count_ambiguous = (lambda x: (None, None)), (lambda: 0)

    summary = results.record_run(
        report.executions,
        repo=repo,
        config=cfg,
        key=args.key,
        run_id=args.run_id,
        url=args.url,
        attempt=args.attempt,
        commit=args.commit,
        tested_commit=args.tested_commit,
        target=args.target,
        out=args.out,
        source="junit",
        files=report.files,
        digest=report.digest,
        mapper=mapper,
        notes=notes,
    )
    counts = summary["counts"]
    cases, unmapped = counts.get("cases"), counts.get("unmapped")
    summary["mapped"] = cases - unmapped if cases is not None and unmapped is not None else None
    summary["unmapped"] = unmapped
    merged = summary["written"]  # a no-op, or green input on a first run, is not written
    summary["ambiguous"] = count_ambiguous() if merged else None
    if merged and cases and summary["mapped"] * 2 < cases:
        summary["notes"].append(
            f"only {summary['mapped']} of {cases} tests mapped to a test id: often a wrong "
            "checkout, or jest-junit without addFileAttribute"
        )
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
        "schema": RECORD_SCHEMA,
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
        _dump(engine.status(repo=args.repo, config=args.config, rev=args.rev, scope=scope))
    elif args.command == "record":
        _dump(_record(args))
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
