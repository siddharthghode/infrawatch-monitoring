#!/usr/bin/env python3
"""Entry point for the InfraWatch Linux Server Monitoring Agent."""

from __future__ import annotations

import logging
import os
from pathlib import Path
import signal
import sys
from typing import Sequence

# Allow running directly as `python3 agent/infrawatch_agent.py` as well as `python3 -m agent.infrawatch_agent`
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from agent.config import load_config  # noqa: E402
from agent.server import AgentRuntime, configure_logging, create_http_server  # noqa: E402


LOGGER = logging.getLogger("infrawatch.main")


def main(argv: Sequence[str] | None = None) -> int:
    """Start the InfraWatch monitoring agent or run a one-shot collection."""
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    run_once = "--once" in raw_argv
    filtered_argv = [arg for arg in raw_argv if arg != "--once"]

    config = load_config(filtered_argv)
    configure_logging(config)

    runtime = AgentRuntime(config)
    if run_once:
        snap = runtime.collect_once()
        sys.stdout.write(snap.metrics_text)
        return 0

    server = create_http_server(runtime)
    runtime.start_background_loop()

    def _shutdown_handler(signum: int, _frame: object) -> None:
        LOGGER.info("Received signal %s; shutting down InfraWatch agent...", signum)
        runtime.stop_background_loop()
        server.shutdown()

    signal.signal(signal.SIGINT, _shutdown_handler)
    signal.signal(signal.SIGTERM, _shutdown_handler)

    LOGGER.info(
        "InfraWatch agent listening on http://%s:%d (interval=%.1fs, pid=%d)",
        config.host,
        config.port,
        config.collection_interval,
        os.getpid(),
    )
    try:
        server.serve_forever()
    finally:
        runtime.stop_background_loop()
        server.server_close()
        LOGGER.info("InfraWatch agent stopped cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
