"""AWA image viewer: the AWA data's camera frames, step by step, with the beam's position, flags and trust.

Run `awa-image-viewer DATA [--port N]` and open http://127.0.0.1:8061. It is the data viewer's dataset, step and frame
panel alone (`awa_twin_apps.data_viewer`, whose page and analysis it uses), for working on how the beam is found and
which steps are trusted for calibration. Each step's flags and trust come from its own fit (`Viewer.trust()`), so a step is
judged without fitting every step of the dataset.

The analysis (`awa_twin_apps.beam_image`) and the data viewer's server module are reloaded when either file changes,
and the page then shows the step again: edit the analysis (its constants or functions), save, and look at the frame. A module that fails to load leaves the last one in
use and its error on the page.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import argparse
import http
import http.server
import importlib
import json
import mimetypes
import pathlib
import threading
import traceback
import urllib.parse

from awa_twin_apps import beam_image
from awa_twin_apps import preprocess
from awa_twin_apps import scans
from awa_twin_apps.data_viewer import server as data_viewer

DEFAULT_PORT = 8061
STATIC = pathlib.Path(__file__).resolve().parent / "static"
VIEWER = None


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        try:
            if u.path == "/api/version":
                b = json.dumps(VIEWER.version()).encode()
            else:
                m, v = VIEWER.current()
                b = m.api(v, u.path, urllib.parse.parse_qs(u.query))
        # any error of the analysis being worked on is shown on the page, not only a bad request's
        except Exception as e:
            traceback.print_exc()
            return self._send(
                json.dumps({"error": _error(e)}).encode(),
                "application/json",
                status=http.HTTPStatus.BAD_REQUEST,
            )
        if b is None:
            return self._static(u.path)
        self._send(b, "application/json")

    def log_message(self, format, *args):  # quieter than the default: errors only
        pass

    def _send(self, body, content_type, status=http.HTTPStatus.OK):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _static(self, path):
        """This app's page (`index.html`), else the data viewer's files (its script and style)."""
        n = path.lstrip("/") or "index.html"
        for d in (STATIC, data_viewer.STATIC):
            f = (d / n).resolve()
            if d in f.parents and f.is_file():
                return self._send(
                    f.read_bytes(), mimetypes.guess_type(f.name)[0] or "text/plain"
                )
        self._send(b"not found", "text/plain", status=http.HTTPStatus.NOT_FOUND)


class Reloader:
    """The analysis, the data viewer's server module and a `Viewer` of it, all made again when either module's file
    changes (its caches go with it, so every step is analyzed again)."""

    def __init__(self, data: pathlib.Path):
        self._data = data
        # the files' listing (`scans.datasets()`) is not reloaded: it takes seconds
        self._datasets = scans.datasets(data)
        self._error = None
        self._lock = threading.Lock()
        self._module = data_viewer
        self._mtime = self._stat()
        self._viewer = data_viewer.Viewer(data, datasets=self._datasets)

    def current(self) -> tuple:
        """(the server module, viewer), reloaded first if a module's file changed: the analysis first, which the server
        uses."""
        with self._lock:
            t = self._stat()
            if t != self._mtime:
                self._mtime = t
                try:
                    importlib.reload(beam_image)
                    m = importlib.reload(self._module)
                    self._viewer = m.Viewer(self._data, datasets=self._datasets)
                    self._module, self._error = m, None
                    print(f"reloaded {m.__file__}", flush=True)
                # a module being edited can fail in any way; the last one that loaded stays
                except Exception as e:
                    traceback.print_exc()
                    self._error = _error(e)
            return self._module, self._viewer

    def version(self) -> dict:
        """`{version, error}`: the modules' latest modification time, which changes when they are reloaded, and the
        error of the last reload (None if it loaded)."""
        self.current()
        return {"version": self._mtime, "error": self._error}

    def _stat(self) -> float:
        return max(
            pathlib.Path(m.__file__).stat().st_mtime for m in (beam_image, self._module)
        )


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("data", type=pathlib.Path, help="the directory of the AWA data")
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    a = p.parse_args()
    m = preprocess.missing(a.data)
    if m:
        p.error(m)
    global VIEWER
    try:
        VIEWER = Reloader(a.data)
    except ValueError as e:
        p.error(str(e))
    print(f"AWA image viewer: http://127.0.0.1:{a.port} (data {a.data})", flush=True)
    http.server.ThreadingHTTPServer(("0.0.0.0", a.port), Handler).serve_forever()


def _error(e: Exception) -> str:
    """`e` and where it was raised, in one line."""
    t = traceback.extract_tb(e.__traceback__)
    w = f" ({pathlib.Path(t[-1].filename).name}:{t[-1].lineno})" if t else ""
    return f"{type(e).__name__}: {e}{w}"


if __name__ == "__main__":
    main()
