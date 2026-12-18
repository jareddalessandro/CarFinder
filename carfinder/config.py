"""Loads config.yaml (merged over defaults) and secrets from .env."""
import copy
import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent

DEFAULTS = {
    "location": {"zip": None, "radius_miles": 250},
    "searches": [],
    "filters": {
        "hybrid_only": False,
        "awd_only": False,
        "include_unverified": True,
        "conditions": ["new", "used", "cpo"],
        "max_price": None,
        "max_used_miles": None,
        "trims": {},
        "hide_above_market": True,
        "exclude_accidents": True,
        "require_history": False,
    },
    "autodev": {
        "monthly_call_budget": 900,
        "page_size": 100,
        "max_pages_per_search": 25,
        "sort": "price.asc",
        "server_side_filters": True,
    },
    "market": {"enabled": True, "refresh_days": 7, "reserve_calls": 100},
    "scout": {"enabled": True, "model": "gpt-5", "every_n_days": 1},
    "scoring": {"price_drop_alert_dollars": 250, "min_comparables": 3},
    "report": {"output_dir": "reports", "top_n": 30, "open_after_run": False},
    "email": {
        "enabled": False,
        "to": None,
        "from": None,
        "smtp_host": "smtp.gmail.com",
        "smtp_port": 587,
        "only_when_changes": True,
    },
    "data_dir": "data",
}


def _merge(base, override):
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load_env(path):
    """Minimal .env reader: KEY=VALUE lines; real environment variables win."""
    path = Path(path)
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        if value and not os.environ.get(key.strip()):
            os.environ[key.strip()] = value


def load_config(path=None):
    path = Path(path) if path else ROOT / "config.yaml"
    if not path.is_file():
        raise SystemExit(
            f"Config file not found: {path}\n"
            f"Copy config.example.yaml to config.yaml and set your ZIP code."
        )
    with open(path, encoding="utf-8") as f:
        cfg = _merge(DEFAULTS, yaml.safe_load(f) or {})

    zip_code = str(cfg["location"]["zip"] or "").strip()
    if not (len(zip_code) == 5 and zip_code.isdigit()):
        raise SystemExit(f"location.zip must be a 5-digit ZIP code, got {zip_code!r}")
    cfg["location"]["zip"] = zip_code
    if not cfg["searches"]:
        raise SystemExit("No searches configured (see config.example.yaml).")

    # Relative paths are relative to the project folder, not the CWD, so the
    # scheduled task works no matter where it starts.
    for section, key in (("report", "output_dir"), (None, "data_dir")):
        holder = cfg[section] if section else cfg
        p = Path(holder[key])
        holder[key] = str(p if p.is_absolute() else ROOT / p)

    load_env(ROOT / ".env")
    return cfg
