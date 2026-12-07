"""Configuration loader for InfraWatch monitoring agent."""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
from typing import Any, Sequence


DEFAULT_EXCLUDED_FS_TYPES = frozenset(
    {
        "autofs",
        "binfmt_misc",
        "bpf",
        "cgroup",
        "cgroup2",
        "configfs",
        "debugfs",
        "devpts",
        "devtmpfs",
        "efivarfs",
        "fuse.gvfsd-fuse",
        "fuse.portal",
        "fusectl",
        "hugetlbfs",
        "mqueue",
        "nsfs",
        "overlay",
        "proc",
        "pstore",
        "ramfs",
        "rpc_pipefs",
        "securityfs",
        "selinuxfs",
        "squashfs",
        "sysfs",
        "tmpfs",
        "tracefs",
    }
)


@dataclass
class AgentConfig:
    """Runtime configuration for the InfraWatch agent."""

    host: str = "0.0.0.0"
    port: int = 9101
    collection_interval: float = 5.0
    proc_path: str = "/proc"
    sys_path: str = "/sys"
    root_path: str = "/"
    log_level: str = "INFO"
    log_file: str = ""
    alert_log_file: str = ""
    top_processes: int = 10
    hostname: str = ""
    excluded_fs_types: frozenset[str] = field(default_factory=lambda: DEFAULT_EXCLUDED_FS_TYPES)

    def validate(self) -> None:
        """Validate configuration bounds and normalize paths."""
        if not (0 <= self.port <= 65535):
            raise ValueError(f"port must be between 0 and 65535, got {self.port}")
        if self.collection_interval <= 0:
            raise ValueError(f"collection_interval must be > 0, got {self.collection_interval}")
        if self.top_processes < 0:
            raise ValueError(f"top_processes must be >= 0, got {self.top_processes}")
        self.proc_path = str(Path(self.proc_path))
        self.sys_path = str(Path(self.sys_path))
        self.root_path = str(Path(self.root_path))
        self.log_level = self.log_level.upper()
        if not self.hostname:
            if self.root_path != "/":
                host_etc_hostname = Path(self.root_path) / "etc" / "hostname"
                try:
                    host_val = host_etc_hostname.read_text(encoding="utf-8").strip()
                    if host_val:
                        self.hostname = host_val
                except OSError:
                    pass
            if not self.hostname:
                self.hostname = os.uname().nodename


def _read_json_config(config_path: str | None) -> dict[str, Any]:
    if not config_path:
        return {}
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"Configuration file must contain a JSON object: {config_path}")
    return data


def _env_or_default(env_name: str, current: Any, cast: Any) -> Any:
    raw = os.environ.get(env_name)
    if raw is None or raw == "":
        return current
    return cast(raw)


def load_config(argv: Sequence[str] | None = None) -> AgentConfig:
    """Build AgentConfig from defaults -> JSON file -> environment -> CLI flags."""
    parser = argparse.ArgumentParser(
        description="InfraWatch Linux Server Monitoring Agent",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--config", default=os.environ.get("INFRAWATCH_CONFIG", ""), help="Path to JSON config file")
    parser.add_argument("--host", default=None, help="HTTP bind address")
    parser.add_argument("--port", type=int, default=None, help="HTTP listen port")
    parser.add_argument("--interval", type=float, default=None, help="Metrics collection interval in seconds")
    parser.add_argument("--proc-path", default=None, help="Path to procfs (e.g., /proc or /host/proc)")
    parser.add_argument("--sys-path", default=None, help="Path to sysfs (e.g., /sys or /host/sys)")
    parser.add_argument("--root-path", default=None, help="Host root mount prefix (e.g., / or /host/root)")
    parser.add_argument("--log-level", default=None, help="Logging level (DEBUG, INFO, WARNING, ERROR)")
    parser.add_argument("--log-file", default=None, help="Optional rotating log file path")
    parser.add_argument("--alert-log-file", default=None, help="Optional alert webhook log file path")
    parser.add_argument("--top-processes", type=int, default=None, help="Number of top processes to expose")
    parser.add_argument("--hostname", default=None, help="Override reported host label")

    args, _ = parser.parse_known_args(argv)
    cfg = AgentConfig()

    file_data = _read_json_config(args.config) if args.config else {}
    for key in (
        "host",
        "port",
        "collection_interval",
        "proc_path",
        "sys_path",
        "root_path",
        "log_level",
        "log_file",
        "alert_log_file",
        "top_processes",
        "hostname",
    ):
        if key in file_data and file_data[key] is not None:
            setattr(cfg, key, file_data[key])
    if "excluded_fs_types" in file_data and isinstance(file_data["excluded_fs_types"], list):
        cfg.excluded_fs_types = frozenset(str(x) for x in file_data["excluded_fs_types"])

    cfg.host = _env_or_default("INFRAWATCH_HOST", cfg.host, str)
    cfg.port = _env_or_default("INFRAWATCH_PORT", cfg.port, int)
    cfg.collection_interval = _env_or_default("INFRAWATCH_INTERVAL", cfg.collection_interval, float)
    cfg.proc_path = _env_or_default("INFRAWATCH_PROC_PATH", cfg.proc_path, str)
    cfg.sys_path = _env_or_default("INFRAWATCH_SYS_PATH", cfg.sys_path, str)
    cfg.root_path = _env_or_default("INFRAWATCH_ROOT_PATH", cfg.root_path, str)
    cfg.log_level = _env_or_default("INFRAWATCH_LOG_LEVEL", cfg.log_level, str)
    cfg.log_file = _env_or_default("INFRAWATCH_LOG_FILE", cfg.log_file, str)
    cfg.alert_log_file = _env_or_default("INFRAWATCH_ALERT_LOG_FILE", cfg.alert_log_file, str)
    cfg.top_processes = _env_or_default("INFRAWATCH_TOP_PROCESSES", cfg.top_processes, int)
    cfg.hostname = _env_or_default("INFRAWATCH_HOSTNAME", cfg.hostname, str)

    if args.host is not None:
        cfg.host = args.host
    if args.port is not None:
        cfg.port = args.port
    if args.interval is not None:
        cfg.collection_interval = args.interval
    if args.proc_path is not None:
        cfg.proc_path = args.proc_path
    if args.sys_path is not None:
        cfg.sys_path = args.sys_path
    if args.root_path is not None:
        cfg.root_path = args.root_path
    if args.log_level is not None:
        cfg.log_level = args.log_level
    if args.log_file is not None:
        cfg.log_file = args.log_file
    if args.alert_log_file is not None:
        cfg.alert_log_file = args.alert_log_file
    if args.top_processes is not None:
        cfg.top_processes = args.top_processes
    if args.hostname is not None:
        cfg.hostname = args.hostname

    cfg.validate()
    return cfg
