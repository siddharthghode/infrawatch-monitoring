"""HTTP exposition server and background collector scheduler for InfraWatch."""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import threading
import time
from typing import Any

from agent import __version__
from agent.collectors import CollectionSnapshot, InfraWatchCollectorManager
from agent.config import AgentConfig


LOGGER = logging.getLogger("infrawatch.server")


def configure_logging(config: AgentConfig) -> None:
    """Configure root logger for stdout and optional rotating log file."""
    level = getattr(logging, config.log_level.upper(), logging.INFO)
    formatter = logging.Formatter(
        fmt="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
    )
    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    root_logger.handlers.clear()

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    root_logger.addHandler(stream_handler)

    if config.log_file:
        try:
            log_path = Path(config.log_file)
            log_path.parent.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                log_path,
                maxBytes=5 * 1024 * 1024,
                backupCount=5,
                encoding="utf-8",
            )
            file_handler.setFormatter(formatter)
            root_logger.addHandler(file_handler)
        except OSError as exc:
            LOGGER.warning("Unable to initialize log file '%s': %s", config.log_file, exc)


class AgentRuntime:
    """Manages periodic metric collection and thread-safe snapshot access."""

    def __init__(self, config: AgentConfig) -> None:
        self.config = config
        self.manager = InfraWatchCollectorManager(config)
        self.started_at = time.time()
        self._lock = threading.Lock()
        self._snapshot: CollectionSnapshot | None = None
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def collect_once(self) -> CollectionSnapshot:
        """Run one collection cycle synchronously and store the snapshot."""
        snapshot = self.manager.collect()
        with self._lock:
            self._snapshot = snapshot
        return snapshot

    def get_snapshot(self) -> CollectionSnapshot:
        """Return latest snapshot, triggering a collection if none exists yet."""
        with self._lock:
            snap = self._snapshot
        if snap is None:
            return self.collect_once()
        return snap

    def is_ready(self) -> bool:
        with self._lock:
            return self._snapshot is not None

    def start_background_loop(self) -> None:
        """Start periodic collection thread."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self.collect_once()
        self._thread = threading.Thread(target=self._run_loop, name="infrawatch-collector", daemon=True)
        self._thread.start()

    def stop_background_loop(self) -> None:
        """Signal collection thread to stop and wait briefly."""
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=5.0)

    def _run_loop(self) -> None:
        LOGGER.info(
            "Background collector started (interval=%.2fs, proc=%s, root=%s)",
            self.config.collection_interval,
            self.config.proc_path,
            self.config.root_path,
        )
        while not self._stop_event.wait(self.config.collection_interval):
            try:
                self.collect_once()
            except Exception as exc:  # pragma: no cover - defensive guard
                LOGGER.exception("Unexpected error during collection cycle: %s", exc)

    def record_alert_webhook(self, payload: dict[str, Any]) -> int:
        """Log incoming Alertmanager webhook payload and persist to alert log file if set."""
        alerts = payload.get("alerts")
        if not isinstance(alerts, list):
            alerts = [payload]

        count = len(alerts)
        self.manager.increment_alerts_received(count)
        for alert in alerts:
            if not isinstance(alert, dict):
                continue
            labels = alert.get("labels", {})
            annotations = alert.get("annotations", {})
            LOGGER.warning(
                "ALERT [%s] name=%s severity=%s instance=%s summary=%s",
                alert.get("status", "unknown"),
                labels.get("alertname", "unknown"),
                labels.get("severity", "unknown"),
                labels.get("instance", "unknown"),
                annotations.get("summary", ""),
            )

        if self.config.alert_log_file:
            try:
                alert_path = Path(self.config.alert_log_file)
                alert_path.parent.mkdir(parents=True, exist_ok=True)
                record = {
                    "received_at": time.time(),
                    "status": payload.get("status", "unknown"),
                    "alerts": alerts,
                }
                with alert_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(record) + "\n")
            except OSError as exc:
                LOGGER.warning("Unable to write alert log '%s': %s", self.config.alert_log_file, exc)

        return count


def create_http_server(runtime: AgentRuntime) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer bound to runtime.config."""

    class InfraWatchHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            LOGGER.debug("%s - %s", self.address_string(), format % args)

        def _send_bytes(self, status: int, content_type: str, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, status: int, data: Any) -> None:
            payload = json.dumps(data, indent=2).encode("utf-8")
            self._send_bytes(status, "application/json; charset=utf-8", payload)

        def do_GET(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path == "/metrics":
                snap = runtime.get_snapshot()
                self._send_bytes(
                    HTTPStatus.OK,
                    "text/plain; version=0.0.4; charset=utf-8",
                    snap.metrics_text.encode("utf-8"),
                )
                return

            if path == "/healthz":
                snap = runtime.get_snapshot()
                unavailable = [
                    name for name, st in snap.collector_stats.items() if not st.available
                ]
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "version": __version__,
                        "host": runtime.config.hostname,
                        "uptime_seconds": round(time.time() - runtime.started_at, 2),
                        "collection_interval_seconds": runtime.config.collection_interval,
                        "last_collection_duration_seconds": round(snap.duration_seconds, 6),
                        "unavailable_collectors": unavailable,
                    },
                )
                return

            if path == "/readyz":
                if runtime.is_ready():
                    self._send_json(HTTPStatus.OK, {"status": "ready"})
                else:
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"status": "initializing"})
                return

            if path == "/api/v1/summary":
                snap = runtime.get_snapshot()
                self._send_json(HTTPStatus.OK, snap.summary)
                return

            if path == "/":
                body = (
                    "InfraWatch Monitoring Agent\n"
                    "Endpoints:\n"
                    "  GET  /metrics         - Prometheus exposition metrics\n"
                    "  GET  /healthz         - Agent liveness & collector status\n"
                    "  GET  /readyz          - Agent readiness probe\n"
                    "  GET  /api/v1/summary  - JSON metrics summary\n"
                    "  POST /webhook         - Alertmanager webhook receiver\n"
                ).encode("utf-8")
                self._send_bytes(HTTPStatus.OK, "text/plain; charset=utf-8", body)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found", "path": path})

        def do_POST(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path != "/webhook":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found", "path": path})
                return

            try:
                content_length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length"})
                return

            raw_body = self.rfile.read(max(0, content_length))
            try:
                payload = json.loads(raw_body.decode("utf-8") or "{}")
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid JSON: {exc}"})
                return

            if not isinstance(payload, dict):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Expected JSON object payload"})
                return

            count = runtime.record_alert_webhook(payload)
            self._send_json(HTTPStatus.OK, {"status": "accepted", "alerts_processed": count})

    class ReusableThreadingHTTPServer(ThreadingHTTPServer):
        allow_reuse_address = True
        daemon_threads = True

    return ReusableThreadingHTTPServer((runtime.config.host, runtime.config.port), InfraWatchHandler)
