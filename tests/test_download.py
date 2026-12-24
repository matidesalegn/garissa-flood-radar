"""The UNOSAT download against a real local server that drops connections and sends error pages."""
from __future__ import annotations

import io
import re
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import pytest

from garissa_flood import cli, evaluate, remote


def make_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:                            # stored, so a cut or a flipped byte is a real loss
        z.writestr("pkg/layer.shp", np.random.default_rng(1).bytes(300_000))
        z.writestr("pkg/layer.dbf", b"rows" * 1000)
    return buf.getvalue()


ZIP = make_zip()
DAMAGED = ZIP[:200_000] + b"\0" * 1000 + ZIP[201_000:]


@pytest.fixture
def server():
    """`plan` holds one behaviour per request; after that every request is answered in full."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            srv = self.server
            srv.asked.append(self.headers.get("Range"))
            act = srv.plan.pop(0) if srv.plan else {}
            body, start = act.get("body", ZIP), 0
            status, kind = act.get("status", 200), act.get("kind", "application/zip")
            asked = re.fullmatch(r"bytes=(\d+)-", self.headers.get("Range") or "")
            if asked and act.get("ranges", True) and status == 200 and kind == "application/zip":
                start = int(asked[1])
                status = 206 if start < len(body) else 416
            rest = body[start:]
            self.send_response(status)
            self.send_header("Content-Type", kind)
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}")
            if act.get("length", True):
                self.send_header("Content-Length", str(len(rest)))
            self.end_headers()
            self.wfile.write(rest[:act.get("cut", len(rest))])      # a cut body, then the connection closes

        def log_message(self, *_):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.plan, srv.asked = [], []
    srv.url = f"http://127.0.0.1:{srv.server_port}/a.zip"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def get(srv, dest, **kw):
    return remote.download_zip(srv.url, dest, **{"wait": 0, "tries": 3, **kw})


def test_a_dropped_download_is_resumed(server, tmp_path):
    server.plan = [{"cut": 100_000}, {"cut": 50_000}]
    dest = get(server, tmp_path / "u.zip")
    assert dest.read_bytes() == ZIP
    assert server.asked == [None, "bytes=100000-", "bytes=150000-"]
    assert not dest.with_suffix(".part").exists()


def test_a_server_that_cannot_resume_starts_again(server, tmp_path):
    server.plan = [{"cut": 100_000}, {"ranges": False}]
    assert get(server, tmp_path / "u.zip").read_bytes() == ZIP


@pytest.mark.parametrize("left", [ZIP[:120_000], DAMAGED, b"<html>busy</html>", b""],
                         ids=["cut short", "damaged", "error page", "empty"])
def test_a_bad_file_already_in_place_is_repaired(server, tmp_path, left):
    dest = tmp_path / "u.zip"
    dest.write_bytes(left)
    assert get(server, dest).read_bytes() == ZIP


def test_a_whole_file_is_not_fetched_again(server, tmp_path):
    dest = tmp_path / "u.zip"
    dest.write_bytes(ZIP)
    get(server, dest)
    assert server.asked == []


def test_a_web_page_is_never_saved_as_the_zip(server, tmp_path):
    page = {"body": b"<html>Sorry</html>", "kind": "text/html"}
    dest = tmp_path / "u.zip"
    server.plan = [{"cut": 100_000}, page]                          # one page in the middle does not lose the download
    assert get(server, dest).read_bytes() == ZIP
    dest.unlink()
    server.plan = [page] * 3
    with pytest.raises(remote.DownloadError, match=r"web page \(text/html\).*in a browser"):
        get(server, dest)
    assert not dest.exists()


@pytest.mark.parametrize(("act", "times", "message"), [
    ({"cut": 0}, 3, "dropped at 0.0 of 0.3 MB"),
    ({"body": DAMAGED}, 3, "arrived damaged"),
    ({"cut": 90_000, "length": False}, 3, "arrived damaged"),
    ({"status": 404, "body": b"", "kind": "text/html"}, 1, "404"),
], ids=["no data", "always damaged", "no size given", "gone"])
def test_it_stops_with_a_clear_message(server, tmp_path, act, times, message):
    server.plan = [dict(act) for _ in range(20)]
    with pytest.raises(remote.DownloadError, match=message):
        get(server, tmp_path / "u.zip")
    assert len(server.asked) == times and not (tmp_path / "u.zip").exists()


def test_the_command_says_what_to_do_instead_of_a_traceback(monkeypatch):
    def fail(cfg):
        raise remote.DownloadError("could not download u.zip: it dropped")
    monkeypatch.setattr(evaluate, "fetch_unosat", fail)
    with pytest.raises(SystemExit, match="garissa-flood fetch-unosat: could not download u.zip"):
        cli.main(["fetch-unosat"])


def test_scoring_a_broken_package_says_to_fetch_it_again(tmp_path):
    (tmp_path / "u.zip").write_bytes(ZIP[:1000])
    with pytest.raises(remote.DownloadError, match="fetch-unosat"):
        evaluate.read_unosat(tmp_path / "u.zip", {"flood": "x"})
