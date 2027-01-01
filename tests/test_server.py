"""Regression checks for the local desktop transport. Never connect off loopback."""
import errno
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import threading
from types import SimpleNamespace

import pytest

from hpr import server


def app():
    stop = threading.Event()
    return SimpleNamespace(stop=stop, begin_close=stop.set)


def test_real_port_collision_and_document_origin(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_bytes(b"test document")
    original = server.secrets.randbelow
    with server.Server(app(), tmp_path) as busy:
        occupied = busy.server_port
        assert busy.server_address == ("127.0.0.1", occupied)
        assert 49152 <= occupied <= 65535
        attempted = []

        def draw(limit):
            assert limit == 16384
            candidate = original(limit) if attempted else occupied - 49152
            attempted.append(candidate)
            return candidate

        monkeypatch.setattr(server.secrets, "randbelow", draw)
        with server.Server(app(), tmp_path) as live:
            assert len(attempted) >= 2
            assert live.server_port != occupied
            assert live.server_port == 49152 + attempted[-1]
            assert live.url == f"http://127.0.0.1:{live.server_port}{live.prefix}"
            thread = threading.Thread(target=live.serve_forever, args=(0.03,), daemon=True)
            thread.start()
            conn = HTTPConnection(*live.server_address, timeout=4)
            try:
                conn.request("GET", live.prefix)
                response = conn.getresponse()
                assert response.status == 200 and response.read() == b"test document"
                conn.request("GET", busy.prefix)
                denied = conn.getresponse()
                assert denied.status == 403 and denied.will_close
                denied.read()
                conn.request("GET", live.prefix, headers={"Origin": busy.origin})
                other = conn.getresponse()
                assert other.status == 403 and other.will_close
                other.read()
            finally:
                conn.close()
                live.shutdown()
                thread.join(timeout=4)
            assert not thread.is_alive()


@pytest.mark.parametrize("code", [errno.EADDRINUSE, errno.EACCES])
def test_reserved_and_in_use_ranges_are_bounded(tmp_path, monkeypatch, code):
    calls = []

    def fail(s):
        calls.append(s.server_address)
        raise OSError(code, "in use")

    monkeypatch.setattr(ThreadingHTTPServer, "server_bind", fail)
    with pytest.raises(OSError, match="未找到可用的本地端口") as error:
        server.Server(app(), tmp_path)
    assert len(calls) == 32 and error.value.__cause__.errno == code
    assert all(host == "127.0.0.1" and 49152 <= port <= 65535 for host, port in calls)


def test_only_retries_bind_conflicts(tmp_path, monkeypatch):
    calls = []

    def fail(s):
        calls.append(s.server_address)
        raise OSError(errno.EBADF, "closed")

    monkeypatch.setattr(ThreadingHTTPServer, "server_bind", fail)
    with pytest.raises(OSError) as error:
        server.Server(app(), tmp_path)
    assert len(calls) == 1 and error.value.errno == errno.EBADF

