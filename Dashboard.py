"""Shows the pipeline as a page in the browser.

A web page may not open File Explorer by itself, so it asks this small server to do it.
The server runs only while the pipeline window is open and only answers this computer.
"""
import json
import logging
import os
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import Text_Report
from Folder_to_Report_config import CONFIG, REPO_DIR, UNRECOGNIZED, review_dir

log = logging.getLogger("wirebond")

PAGE = os.path.join(REPO_DIR, "Dashboard.html")
PORT = 8765


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False     # on Windows, reuse would let two runs share one port


class Dashboard:
    def __init__(self):
        self.server = None
        self.status = "Starting"
        self.progress = None        # a Progress object while modules are processed
        self.rows, self.version = [], 0
        self.problems = {"corrupted": [], "unrecognized": [], "failed": []}

    def start(self):
        """Serve the page and open it in the browser. Returns its address."""
        handler = type("Handler", (Handler,), {"dashboard": self})
        try:
            self.server = Server(("127.0.0.1", PORT), handler)
        except OSError:             # port taken, for example by an earlier window
            self.server = Server(("127.0.0.1", 0), handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.refresh()
        webbrowser.open(self.url)
        return self.url

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_port}/"

    def refresh(self, bad_photos=None, failed=None):
        """Reload the reports, so the page shows the latest modules."""
        if self.server is None:
            return
        if bad_photos is not None:
            photos = [(module, name, reason) for module, found in bad_photos.items()
                      for name, reason in sorted(found.items())]
            self.problems = {
                "corrupted": [f"{m} / {n} - {r}" for m, n, r in photos if r != UNRECOGNIZED],
                "unrecognized": [f"{m} / {n}" for m, n, r in photos if r == UNRECOGNIZED],
                "failed": [f"{m} - {r}" for m, r in (failed or {}).items()],
            }
        rows = Text_Report.load_rows()
        for row in rows:
            row["level"] = {Text_Report.RED: "red", Text_Report.GREEN: "green"}.get(Text_Report.row_color(row), "")
            row["has_review"] = os.path.isdir(review_dir(row["module"]))
        self.rows = rows
        self.version += 1

    def state(self):
        return {"status": self.status, "version": self.version,
                "progress": self.progress.snapshot() if self.progress else None,
                "problems": self.problems}

    def table(self):
        return {"columns": Text_Report.COLUMNS, "legend": Text_Report.LEGEND, "tags": list(Text_Report.TAG_COLORS),
                "page_size": CONFIG["TABLE_ROWS"], "red_limit": CONFIG["RED_PER_100_IMAGES"], "rows": self.rows}

    def open_folder(self, module):
        """Open a review folder in File Explorer. Only modules in the table are accepted."""
        if module not in {row["module"] for row in self.rows} or not os.path.isdir(review_dir(module)):
            return False
        os.startfile(os.path.normpath(review_dir(module)))
        return True


class Handler(BaseHTTPRequestHandler):
    dashboard = None

    def reply(self, code, body=b"", kind="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def is_local(self):
        """Refuse requests that other web sites try to send here."""
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.is_local():
            return self.reply(403)
        if self.path == "/":
            with open(PAGE, "rb") as f:
                return self.reply(200, f.read(), "text/html")
        if self.path == "/state":
            return self.reply(200, self.dashboard.state())
        if self.path == "/table":
            return self.reply(200, self.dashboard.table())
        self.reply(404)

    def do_POST(self):
        # Browsers do not let other sites send this header without permission.
        if not self.is_local() or self.headers.get("X-Wirebond") != "1" or self.path != "/open":
            return self.reply(403)
        try:
            module = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 1000)))["module"]
            self.reply(200 if self.dashboard.open_folder(module) else 404)
        except (ValueError, KeyError, TypeError):
            self.reply(400)
        except OSError as e:
            log.error("Could not open the review folder: %s", e)
            self.reply(500)

    def log_message(self, *args):
        pass        # requests would clutter the terminal
