"""Validation tests for InfraWatch Grafana dashboard, Bash scripts, and host resolution."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from agent.config import AgentConfig


REPO_ROOT = Path(__file__).resolve().parent.parent


class TestStackConfigurations(unittest.TestCase):
    def test_grafana_dashboard_structure_and_panels(self) -> None:
        dashboard_path = REPO_ROOT / "grafana" / "dashboards" / "infrawatch-overview.json"
        data = json.loads(dashboard_path.read_text(encoding="utf-8"))

        self.assertEqual(data["uid"], "infrawatch-overview")
        self.assertGreaterEqual(len(data["panels"]), 18)

        titles = {panel["title"] for panel in data["panels"]}
        expected_titles = {
            "Server Uptime",
            "CPU Usage",
            "RAM Usage",
            "Max Disk Usage",
            "CPU Utilization by Mode (%)",
            "RAM & Swap Utilization (%)",
            "Disk Space Utilization by Mountpoint (%)",
            "Disk I/O Throughput (Read / Write Bytes/s)",
            "Network Traffic (RX / TX Bytes/s)",
            "Processes by Kernel State & Runnable Queue",
            "Top Processes by Resident Memory (RSS)",
            "Monitored Scrape Targets Availability",
        }
        self.assertTrue(expected_titles.issubset(titles))

        for panel in data["panels"]:
            self.assertEqual(panel["datasource"]["uid"], "prometheus")
            self.assertGreater(len(panel["targets"]), 0)

    def test_bash_scripts_syntax_and_help(self) -> None:
        scripts_dir = REPO_ROOT / "scripts"
        scripts = sorted(scripts_dir.glob("*.sh"))
        self.assertGreaterEqual(len(scripts), 6)

        for script in scripts:
            proc = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=f"Syntax check failed for {script}: {proc.stderr}")

            if script.name != "common.sh":
                help_proc = subprocess.run([str(script), "--help"], capture_output=True, text=True)
                self.assertEqual(help_proc.returncode, 0, msg=f"--help failed for {script}: {help_proc.stderr}")
                self.assertIn("Usage:", help_proc.stdout)

    def test_clean_logs_dry_run(self) -> None:
        clean_script = REPO_ROOT / "scripts" / "clean_logs.sh"
        proc = subprocess.run(
            [str(clean_script), "--days", "7", "--dry-run"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertIn("Log cleanup complete", proc.stdout)

    def test_host_hostname_resolution_from_root_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            etc_dir = Path(tmp) / "etc"
            etc_dir.mkdir(parents=True, exist_ok=True)
            (etc_dir / "hostname").write_text("prod-linux-01\n", encoding="utf-8")

            cfg = AgentConfig(root_path=tmp)
            cfg.validate()
            self.assertEqual(cfg.hostname, "prod-linux-01")


if __name__ == "__main__":
    unittest.main()
