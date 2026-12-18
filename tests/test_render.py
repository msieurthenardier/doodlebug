"""render_json lives in a neutral module, so the MCP server does not depend on the CLI."""

import ast
import json
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src" / "doodlebug"


def test_render_json_text() -> None:
    from doodlebug import render

    obj = {"b": [1, 2], "a": {"x": "y"}}
    assert render.render_json(obj) == json.dumps(obj, indent=2)


def test_cli_uses_the_same_function() -> None:
    from doodlebug import cli, render

    assert cli.render_json is render.render_json


def test_mcp_server_does_not_import_cli() -> None:
    tree = ast.parse((SRC / "mcp_server.py").read_text())
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            names.add(node.module)
            names.update(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
    assert "doodlebug.cli" not in names
    assert "doodlebug.cli" not in {n for n in names if n}
