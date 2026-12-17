"""The query pipeline behind ``doodlebug.engine``, one module per stage (internal; not exported).

- ``text``: leaf helpers for printing terms and paths (imports nothing from this package).
- ``notes``: a note is data (a code and its parameters); one table renders them, in slot order.
- ``state``: the dataclasses the stages share.
- ``prepare``: config, discovery and scope; argument checks.
- ``refresh``: keyword entries and vectors for the tests in scope, within a budget.
- ``vectors``: what the cache holds, the semantic pass, and the background-build hook.
- ``rank``: the keyword stage and the fusion with the semantic scores.
- ``render``: the notes of a query and the JSON that describes it.

``engine`` imports this package; no module here imports ``engine``.
"""
