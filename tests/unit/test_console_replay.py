"""Replayed console history must not make the browser's terminal answer old queries."""
import socket

import pytest

from labd.console import QUERIES, Session

ASKED = [b"\x1b[c", b"\x1b[0c", b"\x1b[>c", b"\x1b[=c", b"\x1b[5n", b"\x1b[6n", b"\x1b[?6n", b"\x1b[?12$p",
         b"\x1b[>q", b"\x1b[18t", b"\x1bZ", b"\x1b]10;?\x07", b"\x1b]11;?\x1b\\", b"\x1b]4;1;?\x07",
         b"\x1bP$qm\x1b\\", b"\x1bP+q544e\x1b\\"]
KEPT = [b"plain text\r\n", b"\x1b[31mred\x1b[0m", b"\x1b[2J\x1b[H", b"\x1b[?1049h", b"\x1b[10;20r",
        b"\x1b]0;title\x07", b"\x1b]10;#ffffff\x07", b"\x1b[>4;2m", b"\x1b[22;0;0t", b"\x1b[?25l"]


@pytest.mark.parametrize("query", ASKED)
def test_queries_are_removed(query):
    assert QUERIES.sub(b"", b"a" + query + b"b") == b"ab"


@pytest.mark.parametrize("output", KEPT)
def test_ordinary_output_is_untouched(output):
    assert QUERIES.sub(b"", output) == output


class Silent:
    def read(self):
        return b""

    def close(self):
        pass


def test_history_is_replayed_without_queries():
    session = Session(Silent(), lambda: None)
    session.backlog += b"$ vim\x1b[>c\x1b]11;?\x07 done"
    ours, theirs = socket.socketpair()
    try:
        session.attach(ours)
        assert theirs.recv(100) == b"$ vim done"
    finally:
        session.close()
        theirs.close()
