"""The docs stay true to the code: assertions, never snapshots."""

from __future__ import annotations

import json
import re
from pathlib import Path

from doodlebug import cli, results

ROOT = Path(__file__).resolve().parent.parent
CONSUMERS = ("the-one", "grafana", "discourse", "nextjs")


def _commands() -> list[str]:
    parser = cli.build_parser()
    sub = next(a for a in parser._actions if a.dest == "command")
    return list(sub.choices)


def test_every_subcommand_is_in_the_readme():
    readme = (ROOT / "README.md").read_text()
    for name in _commands():
        assert f"dbug {name}" in readme, name


def test_the_interface_record_example_is_a_valid_record(tmp_path):
    text = (ROOT / "docs" / "interface.md").read_text()
    blocks = re.findall(r"```json\n(.*?)```", text, re.S)
    assert blocks, "docs/interface.md needs a json record example"
    path = tmp_path / "example.json"
    path.write_text(blocks[0])
    rec = results.read(path)
    assert results.dumps(rec) == blocks[0]  # it is also the deterministic serialization
    assert json.loads(blocks[0])["schema"] == "doodlebug.record/2"


def test_the_interface_doc_has_the_results_sections():
    text = (ROOT / "docs" / "interface.md").read_text()
    for heading in ("### `dbug record`", "### `dbug tag`", "### The record format"):
        assert heading in text
    assert "### Compatibility" in text
    for heading in (
        "### `dbug record`",
        "### `dbug tag`",
        "### The record format",
        "### Compatibility",
        "### Where files live",
        "### `dbug measure`",
    ):
        assert text.count(f"\n{heading}\n") == 1, heading
    compat = text.split("### Compatibility")[1].split("###")[0]
    assert (
        "doodlebug.record/1" in compat
        and "doodlebug.record/2" in compat
        and "doodlebug.query/1" in compat
    )
    assert "Settled in Flight 3" in text
    assert "The results file schema" not in text


def test_the_recipe_names_no_consumer_and_keeps_expressions_out_of_run_lines():
    text = (ROOT / "docs" / "ci-recipe.md").read_text()
    for name in CONSUMERS:
        assert name not in text
    assert "not exercised" in text
    for run in re.findall(r"^\s*run:\s*(?:\|\n((?:\s{10,}.*\n?)+)|(.*))$", text, re.M):
        assert "${{" not in "".join(run)
