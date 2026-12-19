"""doodlebug: a local search tool over a project's tests.

A coding agent sends a query (words, identifiers, paths or pasted diff text) and gets back the
project's tests ranked by relevance, as JSON cut to a budget, with the evidence for each. It never
runs tests. A *doodlebug* is American slang for a dowsing rod: search is the rod, and the result
says where to dig first.
"""

__version__ = "0.4.0"

from doodlebug.engine import SearchResult, search  # noqa: E402

__all__ = ["SearchResult", "__version__", "search"]
