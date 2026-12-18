"""Text the front ends share: the command line and the MCP server."""

import json


def render_json(obj: dict) -> str:
    """The JSON text a command prints, without the final newline. The MCP tools return the same
    text as their content, so a tool and its command agree byte for byte."""
    return json.dumps(obj, indent=2)
