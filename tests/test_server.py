"""Integration tests for InfraWatch HTTP server, webhook receiver, and background loop."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from agent.config import AgentConfig
from agent.server import AgentRuntime, create_http_server


class TestAgentHttpServer(unittest.TestCase):
    def test_http_endpoints_and_webhook(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_file = Path(tmp) / "agent.log"
            alert_file = Path(tmp) / "alerts.log"
            cfg = AgentConfig(
                host="127.0.0.1",
                port=0,
                collection_interval=0.2,
                log_file=str(log_file),
                alert_log_file=str(alert_file),
                hostname="local-test",
            )
            cfg.validate()
            runtime = AgentRuntime(cfg)
            server = create_http_server(runtime)
            port = server.server_address[1]

            runtime.start_background_loop()
            server_thread = threading.Thread(target=server.serve_forever, daemon=True)
            server_thread.start()

            try:
                base = f"http://127.0.0.1:{port}"

                with urllib.request.urlopen(f"{base}/readyz", timeout=3) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(json.loads(resp.read())["status"], "ready")

                with urllib.request.urlopen(f"{base}/healthz", timeout=3) as resp:
                    self.assertEqual(resp.status, 200)
                    health = json.loads(resp.read())
                    self.assertEqual(health["status"], "ok")
                    self.assertEqual(health["host"], "local-test")

                with urllib.request.urlopen(f"{base}/metrics", timeout=3) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertIn("text/plain", resp.headers.get("Content-Type", ""))
                    metrics = resp.read().decode("utf-8")
                    self.assertIn("infrawatch_agent_up", metrics)
                    self.assertIn("infrawatch_memory_utilization_percent", metrics)
                    self.assertIn("infrawatch_cpu_utilization_percent", metrics)
                    self.assertIn("infrawatch_system_uptime_seconds", metrics)

                with urllib.request.urlopen(f"{base}/api/v1/summary", timeout=3) as resp:
                    self.assertEqual(resp.status, 200)
                    summary = json.loads(resp.read())
                    self.assertIn("cpu_cores", summary)
                    self.assertIn("memory_utilization_percent", summary)

                # Test Alertmanager webhook receiver
                webhook_payload = json.dumps(
                    {
                        "status": "firing",
                        "alerts": [
                            {
                                "status": "firing",
                                "labels": {"alertname": "HighCPUUtilization", "severity": "warning", "instance": "test"},
                                "annotations": {"summary": "CPU high"},
                            }
                        ],
                    }
                ).encode("utf-8")
                req = urllib.request.Request(
                    f"{base}/webhook",
                    data=webhook_payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=3) as resp:
                    self.assertEqual(resp.status, 200)
                    ack = json.loads(resp.read())
                    self.assertEqual(ack["alerts_processed"], 1)

                self.assertTrue(alert_file.exists())
                alert_lines = alert_file.read_text(encoding="utf-8").strip().splitlines()
                self.assertEqual(len(alert_lines), 1)
                self.assertIn("HighCPUUtilization", alert_lines[0])

                import time
                time.sleep(0.35)

                # Verify counter incremented in /metrics after background collection interval
                with urllib.request.urlopen(f"{base}/metrics", timeout=3) as resp:
                    self.assertIn('infrawatch_alerts_received_total{host="local-test"} 1', resp.read().decode("utf-8"))

                # Test 404
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"{base}/does-not-exist", timeout=3)
                self.assertEqual(ctx.exception.code, 404)
            finally:
                runtime.stop_background_loop()
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
