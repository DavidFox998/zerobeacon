"""TrueHost board service — the part that runs on the deploy box.

Stdlib-only HTTP server. Serves the health board and accepts ledger appends
from the VM-side CLI so the board stays current. It does NOT call the Vast
API (no credential lives on the box) and it does NOT rent, watch, or kill
anything — those decisions run from the VM CLI, where the credentials live.

Endpoints:
  GET  /               board HTML
  GET  /api/board.json board data
  GET  /api/status     service status (uptime, ledger length, chain tip)
  POST /api/ledger     append one hash-chained record (bearer token).
                       The server verifies prev_hash against the chain tip
                       and recomputes the record hash; mismatches are refused.

Auth: one bearer token, read from the TRUEHOST_TOKEN env var or from
data/.token (mode 600, generated at install). The token is never logged.
"""
import hashlib
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import board as board_mod
from . import ledger as ledger_mod

STARTED = time.time()


def _load_token(data_dir):
    token = os.environ.get("TRUEHOST_TOKEN")
    if token:
        return token
    path = os.path.join(data_dir, ".token")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    return None


class Handler(BaseHTTPRequestHandler):
    data_dir = "data"
    ledger_path = os.path.join("data", "ledger.jsonl")
    config = {}
    token = None

    def log_message(self, *args):
        pass  # never log request lines (they can carry tokens in headers)

    def _send(self, status, body, ctype="application/json"):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _authed(self):
        if not self.token:
            return False
        auth = self.headers.get("Authorization", "")
        return auth == "Bearer " + self.token

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            board_dir = os.path.join(self.data_dir, "board")
            board_mod.render(self.ledger_path, self.config, board_dir)
            with open(os.path.join(board_dir, "index.html"), "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
        elif self.path == "/api/board.json":
            board_dir = os.path.join(self.data_dir, "board")
            board_mod.render(self.ledger_path, self.config, board_dir)
            with open(os.path.join(board_dir, "board.json"), "rb") as f:
                self._send(200, f.read())
        elif self.path == "/api/status":
            records = ledger_mod.load_records(self.ledger_path)
            ok, count, err = ledger_mod.verify_chain(self.ledger_path)
            self._send(200, {
                "ok": True, "service": "truehost-board", "version": "0.1.0",
                "uptime_s": round(time.time() - STARTED, 1),
                "ledger_records": len(records),
                "chain_ok": ok, "chain_error": err,
                "chain_tip": records[-1]["hash"][:16] if records else None,
            })
        else:
            self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        if self.path != "/api/ledger":
            self._send(404, {"ok": False, "error": "not found"})
            return
        if not self._authed():
            self._send(401, {"ok": False, "error": "missing or unknown bearer token"})
            return
        length = int(self.headers.get("Content-Length", 0))
        try:
            rec = json.loads(self.rfile.read(length).decode())
        except Exception:
            self._send(400, {"ok": False, "error": "bad JSON"})
            return
        records = ledger_mod.load_records(self.ledger_path)
        expected_prev = records[-1]["hash"] if records else ledger_mod.GENESIS_PREV
        if rec.get("prev_hash") != expected_prev:
            self._send(409, {"ok": False,
                             "error": "prev_hash does not match chain tip"})
            return
        body = {k: v for k, v in rec.items() if k != "hash"}
        if ledger_mod.record_hash(expected_prev, body) != rec.get("hash"):
            self._send(400, {"ok": False, "error": "hash mismatch"})
            return
        os.makedirs(os.path.dirname(self.ledger_path) or ".", exist_ok=True)
        with open(self.ledger_path, "a", encoding="utf-8") as f:
            f.write(ledger_mod.canonical(rec) + "\n")
        self._send(201, {"ok": True, "seq": rec.get("seq"), "hash": rec.get("hash")})


def run(data_dir, config, port):
    Handler.data_dir = data_dir
    Handler.ledger_path = os.path.join(data_dir, "ledger.jsonl")
    Handler.config = config
    Handler.token = _load_token(data_dir)
    if not Handler.token:
        raise SystemExit("no TRUEHOST_TOKEN set and no data/.token file — refusing to start unauthenticated")
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print("truehost board listening on 0.0.0.0:%d (data %s)" % (port, data_dir),
          flush=True)
    server.serve_forever()
