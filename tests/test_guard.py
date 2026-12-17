import socket

import pytest

from doodlebug import guard
from doodlebug.cli import main


def test_guard_blocks_network_and_restores():
    original = socket.socket.connect
    with guard.offline_guard():
        with pytest.raises(guard.NetworkBlocked):
            socket.getaddrinfo("example.invalid", 80)
        with pytest.raises(guard.NetworkBlocked):
            socket.socket().connect(("127.0.0.1", 9))
    assert socket.socket.connect is original
    assert socket.getaddrinfo.__name__ == "getaddrinfo"


def test_main_restores_socket(repo, capsys):
    original = socket.socket.connect
    assert main(["status", "--repo", str(repo)]) == 0
    assert socket.socket.connect is original
