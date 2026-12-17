"""Turns HAWKi advertisements into readings."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import logging
from typing import Any

from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.util import dt as dt_util

from .decode import HawkiReading, decode, mfr_from_raw

_LOGGER = logging.getLogger(__name__)


@dataclass
class HawkiUpdate:
    """One advertisement, decoded."""

    reading: HawkiReading
    rssi: int | None
    received: datetime  # when Home Assistant first saw this reading
    is_new: bool = False  # first advert carrying this reading
    stats: Any = None  # history.Stats, filled in by the integration
    extras: dict[str, Any] = field(default_factory=dict)


def reading_key(r: HawkiReading) -> list:
    """What identifies one measurement (battery/temperature can drift between adverts)."""
    return [r.sensor_clock, r.distance_mm, r.no_target, r.nearly_empty]


class HawkiParser:
    """Stateful parser for one monitor.

    The "company ID" changes with every reading, so Home Assistant's merged
    manufacturer_data can hold several old payloads. The raw advertisement is
    used when the receiver provides it; otherwise the payload that is new since
    the last advertisement is taken.

    `last_key`/`last_received` can be seeded from storage, so a restart doesn't
    make an old reading look new.
    """

    def __init__(self, last_key: list | None = None, last_received: float | None = None) -> None:
        self._known: set[int] = set()
        self._payload: bytes | None = None
        self._key: list | None = list(last_key) if last_key is not None else None
        self._received: datetime | None = (
            dt_util.utc_from_timestamp(last_received) if last_received else None
        )

    @property
    def last_key(self) -> list | None:
        return self._key

    @property
    def last_received(self) -> float | None:
        return self._received.timestamp() if self._received else None

    @property
    def last_payload(self) -> bytes | None:
        return self._payload

    def _pick_payload(self, info: BluetoothServiceInfoBleak) -> bytes | None:
        if (p := mfr_from_raw(getattr(info, "raw", None))) is not None and len(p) >= 9:
            self._known = set(info.manufacturer_data)
            return p
        mfr = info.manufacturer_data
        new = [cid for cid in mfr if cid not in self._known]
        self._known = set(mfr)
        candidates = new or ([] if self._payload is not None else list(mfr))
        if not candidates:
            return self._payload
        payloads = [cid.to_bytes(2, "little") + bytes(mfr[cid]) for cid in candidates]
        payloads = [p for p in payloads if decode(p) is not None]
        return payloads[-1] if payloads else self._payload

    def update(self, info: BluetoothServiceInfoBleak) -> HawkiUpdate | None:
        payload = self._pick_payload(info)
        if payload is None or (reading := decode(payload)) is None:
            return None
        key = reading_key(reading)
        is_new = self._received is None or key != self._key
        if is_new:
            self._received = dt_util.utcnow()
            self._key = key
            _LOGGER.debug("HAWKi %s new reading %s", info.address, reading)
        self._payload = payload
        return HawkiUpdate(reading=reading, rssi=info.rssi, received=self._received, is_new=is_new)
