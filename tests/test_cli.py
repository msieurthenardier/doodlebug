from importlib import metadata

import pytest

from doodlebug import __version__
from doodlebug.cli import main


def test_version_prints_and_exits_zero(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f"doodlebug {__version__}"


def test_installed_metadata_version_matches_module():
    assert metadata.version("doodlebug") == __version__


def test_no_arguments_prints_help_and_exits_zero(capsys):
    assert main([]) == 0
    out = capsys.readouterr().out
    assert "usage: doodlebug" in out and "search" in out.lower()
