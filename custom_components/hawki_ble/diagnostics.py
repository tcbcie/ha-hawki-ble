"""Diagnostics download for the Magnus HAWKi."""
from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from . import HawkiConfigEntry, get_runtime
from .decode import decode, status_of
from .options import tank_from_options


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: HawkiConfigEntry) -> dict[str, Any]:
    rt = get_runtime(hass, entry)
    info = rt.last_info
    h = rt.history
    payload = rt.parser.last_payload
    reading = decode(payload) if payload else None
    tank = tank_from_options(entry.options)
    now = dt_util.utcnow().timestamp()
    stats = h.stats(tank, now, reading.distance_mm if reading else None)
    return {
        "options": dict(entry.options),
        "data": dict(entry.data),
        "receiver": None if info is None else {
            "source": info.source,
            "rssi": info.rssi,
            "connectable": info.connectable,
            "name": info.name,
            "raw_advertisement": info.raw.hex() if getattr(info, "raw", None) else None,
        },
        "last_payload": payload.hex() if payload else None,
        "decoded": None if reading is None else {
            **{k: v for k, v in reading.__dict__.items() if k != "payload"},
            "status": status_of(reading),
        },
        "tank": {
            "complete": tank.is_complete(),
            "usable_capacity_l": tank.usable_capacity(),
            "evaluated": tank.evaluate(reading.distance_mm, reading.nearly_empty).__dict__ if reading else None,
        },
        "history": {
            "samples": len(h.samples),
            "first": dt_util.utc_from_timestamp(h.samples[0][0]).isoformat() if h.samples else None,
            "last_10": [[dt_util.utc_from_timestamp(t).isoformat(), d] for t, d in h.samples[-10:]],
            "refills": h.refills,
            "stats": stats.__dict__,
        },
    }
