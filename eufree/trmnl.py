from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from urllib.error import URLError
from urllib.request import Request, urlopen

_LOGGER = logging.getLogger(__name__)

KG_TO_LBS = 2.20462


def send_to_trmnl(trmnl_url: str, log_file: str, stream_limit: int = 60) -> bool:
    latest = _load_latest_reading(log_file)
    if latest is None:
        _LOGGER.error("No readings found in %s", log_file)
        return False

    payload = _build_payload(latest, stream_limit)
    return _post(trmnl_url, payload)


def _load_latest_reading(log_file: str) -> dict | None:
    readings = []
    try:
        with open(log_file) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    readings.append(json.loads(line))
                except json.JSONDecodeError:
                    _LOGGER.warning("Skipping invalid JSON line in %s", log_file)
    except FileNotFoundError:
        _LOGGER.error("Log file not found: %s", log_file)
        return None

    if not readings:
        return None

    readings.sort(
        key=lambda r: r.get("timestamp", ""),
        reverse=True,
    )
    return readings[0]


def _build_payload(reading: dict, stream_limit: int) -> dict:
    weight_lbs = reading["weight_kg"] * KG_TO_LBS
    ts = reading.get("timestamp", "")

    try:
        dt = datetime.fromisoformat(ts)
    except (ValueError, TypeError):
        _LOGGER.warning("Could not parse timestamp %r, using raw string", ts)
        dt = datetime.now(timezone.utc)

    date_str = dt.strftime("%Y-%m-%d")

    return {
        "merge_variables": {
            "readings": [
                {
                    "date": date_str,
                    "value": weight_lbs,
                }
            ]
        },
        "merge_strategy": "stream",
        "stream_limit": stream_limit,
    }


def _post(url: str, payload: dict) -> bool:
    data = json.dumps(payload).encode("utf-8")
    req = Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(req, timeout=15) as resp:
            if 200 <= resp.status < 300:
                _LOGGER.info("TRMNL POST %s -> %s", url, resp.status)
                return True
            _LOGGER.warning(
                "TRMNL POST %s returned status %s", url, resp.status
            )
            return False
    except URLError as exc:
        _LOGGER.error("TRMNL POST %s failed: %s", url, exc)
        return False
