"""The offline guard: the CLI blocks sockets and DNS in its own process (DD13).

It is a check, not a security boundary. The library never installs it; tests use it as a context
manager, which restores the socket module on exit.
"""

from __future__ import annotations

import contextlib
import socket
from collections.abc import Iterator


class NetworkBlocked(RuntimeError):
    """Raised by the guard on any network attempt."""


_METHODS = ("connect", "connect_ex", "sendto")
_FUNCTIONS = (
    "create_connection",
    "getaddrinfo",
    "gethostbyname",
    "gethostbyname_ex",
    "gethostbyaddr",
    "getnameinfo",
)


def _blocked(name: str):
    def blocked(*args, **kwargs):
        raise NetworkBlocked(f"network access is blocked by doodlebug's offline guard ({name})")

    blocked.__name__ = name
    return blocked


@contextlib.contextmanager
def offline_guard() -> Iterator[None]:
    saved_methods = {name: getattr(socket.socket, name) for name in _METHODS}
    saved_functions = {name: getattr(socket, name) for name in _FUNCTIONS}
    try:
        for name in _METHODS:
            setattr(socket.socket, name, _blocked(f"socket.{name}"))
        for name in _FUNCTIONS:
            setattr(socket, name, _blocked(f"socket.{name}"))
        yield
    finally:
        for name, fn in saved_methods.items():
            setattr(socket.socket, name, fn)
        for name, fn in saved_functions.items():
            setattr(socket, name, fn)
