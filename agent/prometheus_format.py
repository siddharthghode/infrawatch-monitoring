"""Prometheus Text Exposition Format (0.0.4) serializer."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Mapping


def escape_label_value(value: str) -> str:
    """Escape a Prometheus label value per the 0.0.4 exposition spec."""
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def escape_help_text(value: str) -> str:
    """Escape HELP docstring text per the 0.0.4 exposition spec."""
    return value.replace("\\", "\\\\").replace("\n", "\\n")


def format_value(value: float | int) -> str:
    """Format a numeric sample value for Prometheus exposition."""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if math.isnan(value):
        return "NaN"
    if math.isinf(value):
        return "+Inf" if value > 0 else "-Inf"
    if value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return f"{value:.6f}".rstrip("0").rstrip(".")


@dataclass
class MetricSample:
    """Single Prometheus metric sample."""

    labels: tuple[tuple[str, str], ...]
    value: float | int


@dataclass
class MetricFamily:
    """A Prometheus metric family (HELP, TYPE, and samples)."""

    name: str
    metric_type: str
    help_text: str
    samples: list[MetricSample] = field(default_factory=list)

    def add(self, value: float | int, labels: Mapping[str, str] | None = None) -> None:
        """Append a sample to this family."""
        label_tuple = tuple(sorted((str(k), str(v)) for k, v in (labels or {}).items()))
        self.samples.append(MetricSample(labels=label_tuple, value=value))


class MetricsRegistry:
    """Collects MetricFamily objects and renders them in Prometheus 0.0.4 format."""

    def __init__(self) -> None:
        self._families: dict[str, MetricFamily] = {}

    def register(self, name: str, metric_type: str, help_text: str) -> MetricFamily:
        """Register or retrieve a metric family."""
        if metric_type not in ("gauge", "counter", "untyped"):
            raise ValueError(f"Unsupported metric type: {metric_type}")
        family = self._families.get(name)
        if family is None:
            family = MetricFamily(name=name, metric_type=metric_type, help_text=help_text)
            self._families[name] = family
        return family

    def add_sample(
        self,
        name: str,
        metric_type: str,
        help_text: str,
        value: float | int,
        labels: Mapping[str, str] | None = None,
    ) -> None:
        """Convenience method to register a family and add one sample."""
        family = self.register(name, metric_type, help_text)
        family.add(value=value, labels=labels)

    def render(self) -> str:
        """Render all registered families to Prometheus text format."""
        lines: list[str] = []
        for name in sorted(self._families):
            family = self._families[name]
            if not family.samples:
                continue
            lines.append(f"# HELP {family.name} {escape_help_text(family.help_text)}")
            lines.append(f"# TYPE {family.name} {family.metric_type}")
            for sample in family.samples:
                if sample.labels:
                    formatted_labels = ",".join(
                        f'{k}="{escape_label_value(v)}"' for k, v in sample.labels
                    )
                    lines.append(f"{family.name}{{{formatted_labels}}} {format_value(sample.value)}")
                else:
                    lines.append(f"{family.name} {format_value(sample.value)}")
        return "\n".join(lines) + ("\n" if lines else "")
