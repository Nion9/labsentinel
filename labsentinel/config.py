"""Configuration loading.

A real deployment points --config at a YAML file describing the hosts to
monitor (local, SSH and Proxmox) and the alert thresholds. With no config
the tool monitors the local machine (--local), which needs no setup. A
--sample source exists only so the dashboard can be tried without hardware.

PyYAML is used to read configs. It is listed in requirements.txt.
"""
from __future__ import annotations

import os
from typing import Any, Dict

DEFAULT_THRESHOLDS = {
    "cpu":  {"warn": 80, "critical": 95},
    "mem":  {"warn": 85, "critical": 95},
    "disk": {"warn": 85, "critical": 95},
}

DEFAULTS: Dict[str, Any] = {
    "interval": 5,             # seconds between polls
    "db_path": "labsentinel.db",
    "thresholds": DEFAULT_THRESHOLDS,
    "hosts": [],               # list of host dicts (see config.example.yaml)
    "remediation": {"auto": False},
}


def _deep_merge(base: Dict[str, Any], over: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path: str | None) -> Dict[str, Any]:
    """Return a config dict, merging file values over defaults."""
    if not path:
        return dict(DEFAULTS)
    if not os.path.exists(path):
        raise FileNotFoundError(f"config not found: {path}")
    with open(path, "r", encoding="utf-8") as fh:
        data = _parse_yaml(fh.read())
    return _deep_merge(DEFAULTS, data)


def _parse_yaml(text: str) -> Dict[str, Any]:
    try:
        import yaml  # type: ignore
    except Exception as exc:  # pragma: no cover - import guard
        raise RuntimeError(
            "PyYAML is required to read a config file. "
            "Install it with `pip install pyyaml`."
        ) from exc
    return yaml.safe_load(text) or {}
