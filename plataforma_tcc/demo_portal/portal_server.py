"""Servidor local do portal fictício."""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FIELDS = ["nome", "email", "documento"]
EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
PAGE = Path(__file__).with_name("portal.html")


def validate(data: dict) -> dict[str, str]:
    errors = {}
    for name in FIELDS:
        value = str(data.get(name, "")).strip()
        if not value:
            errors[name] = f"{name}: campo obrigatório."
    if "email" not in errors and not EMAIL.match(str(data["email"]).strip()):
        errors["email"] = "email: formato inválido."
    return errors


class Portal:
    def __init__(self, output: Path, layout: Path | None, latency: float):
        self.output, self.layout, self.latency = Path(output), layout, latency
        self.lock = threading.Lock()
        self.count = 0

    def save(self, data: dict) -> str:
        time.sleep(self.latency)
        with self.lock:
            self.output.parent.mkdir(parents=True, exist_ok=True)
            is_new = not self.output.exists() or self.output.stat().st_size == 0
            with self.output.open("a", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction="ignore")
                if is_new:
                    writer.writeheader()
                writer.writerow({k: str(data[k]).strip() for k in FIELDS})
                handle.flush()
                os.fsync(handle.fileno())
            self.count += 1
            return f"PROT-{self.count:06d}"

    def write_layout(self, payload: dict) -> None:
        if self.layout is None:
            return
        tmp = self.layout.with_suffix(".tmp")
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp, self.layout)  # escrita atômica


def make_handler(portal: Portal):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            print("portal:", fmt % args, flush=True)

        def _send(self, status: int, body: bytes, ctype: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, obj: dict) -> None:
            self._send(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _read_json(self) -> dict | None:
            try:
                length = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(min(length, 65536)) or b"{}")
            except (ValueError, json.JSONDecodeError):
                return None
            return data if isinstance(data, dict) else None

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/favicon.ico":
                self._send(204, b"", "image/x-icon")
            elif self.path == "/ping":
                self._json(200, {"ok": True})
            else:
                self._json(404, {"ok": False})

        def do_POST(self):
            data = self._read_json()
            if data is None:
                self._json(400, {"ok": False, "errors": {"_": "JSON inválido."}})
            elif self.path == "/save":
                errors = validate(data)
                if errors:
                    self._json(422, {"ok": False, "errors": errors})
                else:
                    self._json(200, {"ok": True, "protocolo": portal.save(data)})
            elif self.path == "/layout":
                portal.write_layout(data)
                self._json(200, {"ok": True})
            else:
                self._json(404, {"ok": False})

    return Handler


def make_server(port: int, output: Path, layout: Path | None = None, latency: float = 0.7) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(Portal(output, layout, latency)))
    server.daemon_threads = True
    return server


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Portal fictício de cadastro (demonstração)")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--layout", type=Path, default=None)
    parser.add_argument("--latency", type=float, default=0.7, help="atraso artificial da resposta, em segundos")
    parser.add_argument("--ttl", type=float, default=0, help="encerra sozinho após N segundos (0 = nunca)")
    args = parser.parse_args(argv)
    server = make_server(args.port, args.output, args.layout, args.latency)
    if args.ttl > 0:
        threading.Timer(args.ttl, server.shutdown).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
