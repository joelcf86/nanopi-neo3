"""Métricas Prometheus mínimas y endpoint HTTP de salud."""
from __future__ import annotations

import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log = logging.getLogger(__name__)


class Metrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._values: dict[str, float] = {}
        self.started = time.time()

    def set(self, key: str, value: float) -> None:
        with self._lock:
            self._values[key] = float(value)

    def inc(self, key: str, amount: float = 1.0) -> None:
        with self._lock:
            self._values[key] = self._values.get(key, 0.0) + amount

    def get(self, key: str) -> float:
        with self._lock:
            return self._values.get(key, 0.0)

    def render(self) -> str:
        with self._lock:
            items = dict(self._values)
        items["nexo_uptime_seconds"] = time.time() - self.started
        lines = []
        for k in sorted(items):
            v = items[k]
            if v == int(v):
                lines.append(f"{k} {int(v)}")
            else:
                lines.append(f"{k} {v:.6f}")
        return "\n".join(lines) + "\n"


def make_handler(metrics: Metrics, health):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path == "/metrics":
                body = metrics.render().encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; version=0.0.4")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path in ("/healthz", "/health"):
                ok, detail = health()
                body = (detail + "\n").encode()
                self.send_response(200 if ok else 503)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, fmt, *args):
            log.debug("http: " + fmt, *args)

    return Handler


def serve(metrics: Metrics, host: str, port: int, health) -> ThreadingHTTPServer | None:
    try:
        srv = ThreadingHTTPServer((host, port), make_handler(metrics, health))
    except OSError as exc:
        log.warning("no se pudo abrir métricas en %s:%s: %s", host, port, exc)
        return None
    t = threading.Thread(target=srv.serve_forever, name="metrics-http", daemon=True)
    t.start()
    log.info("métricas en http://%s:%s/metrics", host, port)
    return srv
