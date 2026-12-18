# doodlebug's own test-run records

Every `pytest` session in this repository, full or partial, records itself here (`[results] dir`
in `doodlebug.toml`; the hook is `tests/conftest.py` and `tests/recording.py`). One
`doodlebug.record/2` file per run; a run with a failure also has its tested state's diff in
`changes/` (a green run stores no diff). They are committed with the work: they are real
development runs. This repository is public, so the records and the stored diffs are public too:
they hold file names and the text of uncommitted changes, which the withholding rules reduce but
do not guarantee to clean. `DOODLEBUG_RECORD=0` turns recording off.

`run.label` says which run is which (here `agent:developer` or `runner`; set it with
`DOODLEBUG_RUN_LABEL`), and `run.selection` holds the pytest arguments that chose the tests.

The format and the rules are in `docs/interface.md`; `uv run dbug status` summarizes this
directory. Change a tag with `dbug tag`, never by hand.
