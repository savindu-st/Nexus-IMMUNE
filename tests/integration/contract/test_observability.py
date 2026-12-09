from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

from immune.observability import metrics

pytestmark = pytest.mark.contract

ROOT = Path(__file__).parents[3]
OPS = ROOT / "ops" / "observability"
_METRIC = re.compile(r"\bimmune_[a-z0-9_]+\b")
_EXPORTER_ALLOWLIST = {"up", "process_cpu_seconds_total"}


def _defined_metrics() -> set[str]:
    names: set[str] = set()
    for metric in metrics.REGISTRY.collect():
        names.add(metric.name)
        names.add(f"{metric.name}_total")
        for sample in metric.samples:
            names.add(sample.name)
            if sample.name.endswith("_total"):
                names.add(sample.name.removesuffix("_total"))
    return names


def test_every_alert_expression_names_a_defined_metric() -> None:
    defined = _defined_metrics()
    rules = yaml.safe_load((OPS / "alerts.yml").read_text(encoding="utf-8"))
    referenced: set[str] = set()
    for group in rules["groups"]:
        for rule in group["rules"]:
            referenced.update(_METRIC.findall(str(rule["expr"])))
    missing = referenced - defined - _EXPORTER_ALLOWLIST
    assert not missing, sorted(missing)
    assert referenced


def test_grafana_dashboard_is_valid_and_names_existing_metrics() -> None:
    dashboard = json.loads((OPS / "grafana-dashboard.json").read_text(encoding="utf-8"))
    assert dashboard["title"] == "IMMUNE pilot"
    defined = _defined_metrics()
    expressions = []
    for panel in dashboard["panels"]:
        for target in panel.get("targets", []):
            expressions.append(str(target["expr"]))
    assert expressions
    for expression in expressions:
        for name in _METRIC.findall(expression):
            assert name in defined, name


def test_no_operator_identity_labels() -> None:
    forbidden = re.compile(r"operator|employee|user|device|email|name$", re.IGNORECASE)
    for metric in metrics.REGISTRY.collect():
        for sample in metric.samples:
            for label in sample.labels:
                assert not forbidden.search(label), (metric.name, label)


def test_prometheus_scrape_config_exists() -> None:
    config = yaml.safe_load((OPS / "prometheus.yml").read_text(encoding="utf-8"))
    assert config["scrape_configs"][0]["metrics_path"] == "/metrics"
    assert config["rule_files"]
