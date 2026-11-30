"""The default suite is offline: real socket connections must be blocked."""

import socket

import pytest


def test_create_connection_is_blocked() -> None:
    with pytest.raises(AssertionError, match="network access is disabled"):
        socket.create_connection(("127.0.0.1", 9))


def test_socket_connect_is_blocked() -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(AssertionError, match="network access is disabled"):
            sock.connect(("127.0.0.1", 9))
    finally:
        sock.close()
