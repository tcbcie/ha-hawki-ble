"""Reading history: refill detection, daily usage and days to empty.

Pure logic (no Home Assistant imports) so it can be unit-tested. Samples are
stored as (unix time, radar distance mm), not litres, so changing the tank
shape later re-computes the whole history with the new geometry.
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Any

from .tank import Tank

KEEP_DAYS = 30
USAGE_WINDOW_DAYS = 14
MIN_SPAN_DAYS = 2.0
MIN_SAMPLES = 6
REFILL_PCT = 5.0  # a rise of at least this many percentage points is a delivery
REFILL_MM = 50  # without tank settings: the oil surface rose this much
REFILL_COOLDOWN_S = 6 * 3600


@dataclass
class Refill:
    ts: float
    before: float  # litres, or % when no capacity, or mm of oil when no tank
    after: float
    unit: str

    @property
    def added(self) -> float:
        return round(self.after - self.before, 1)


@dataclass
class Stats:
    usage_per_day: float | None
    unit: str | None  # "L" or "%"
    days_to_empty: float | None
    span_days: float


def _quantity(tank: Tank, distance: float) -> tuple[float | None, str | None]:
    """Usable litres if the tank has a capacity, else level %, else None."""
    if not tank.is_complete():
        return None, None
    r = tank.evaluate(distance)
    if r.remaining_l is not None and r.capacity_l:
        return r.remaining_l, "L"
    return r.level_pct, "%"


class History:
    def __init__(self, data: dict[str, Any] | None = None) -> None:
        data = data or {}
        self.samples: list[tuple[float, int]] = [tuple(s) for s in data.get("samples", [])]
        self.refills: list[list[float]] = list(data.get("refills", []))
        self.last_key: list | None = data.get("last_key")
        self.last_received: float | None = data.get("last_received")
        self.last_payload: str | None = data.get("last_payload")

    def as_dict(self) -> dict[str, Any]:
        return {
            "samples": [list(s) for s in self.samples],
            "refills": self.refills,
            "last_key": self.last_key,
            "last_received": self.last_received,
            "last_payload": self.last_payload,
        }

    # -- recording -----------------------------------------------------------
    def add(self, ts: float, distance: int, tank: Tank) -> Refill | None:
        """Record a new reading; return a Refill if it completes a delivery."""
        refill = self._detect_refill(ts, distance, tank)
        self.samples.append((ts, int(distance)))
        cutoff = ts - KEEP_DAYS * 86400
        self.samples = [s for s in self.samples if s[0] >= cutoff]
        self.refills = [r for r in self.refills if r[0] >= cutoff]
        if refill:
            self.refills.append([refill.ts, refill.before, refill.after, refill.unit])
        return refill

    def _level(self, tank: Tank, distance: float) -> tuple[float, str]:
        q, unit = _quantity(tank, distance)
        if q is None:
            depth = (tank.inner_height or 0) - distance if tank.is_complete() else -distance
            return depth, "mm"
        return q, unit

    def _detect_refill(self, ts: float, distance: int, tank: Tank) -> Refill | None:
        """Confirmed on the second consecutive reading above the earlier baseline."""
        if len(self.samples) < 2:
            return None
        if self.refills and ts - self.refills[-1][0] < REFILL_COOLDOWN_S:
            return None
        prev_ts, prev_d = self.samples[-1]
        base_samples = self.samples[-4:-1] or self.samples[-2:-1]
        base = median(self._level(tank, d)[0] for _, d in base_samples)
        new, unit = self._level(tank, distance)
        prev, _ = self._level(tank, prev_d)
        if unit == "L":
            cap = tank.usable_capacity() or 0
            threshold = cap * REFILL_PCT / 100
        elif unit == "%":
            threshold = REFILL_PCT
        else:
            threshold = REFILL_MM
        if new - base >= threshold and prev - base >= threshold:
            return Refill(ts=ts, before=round(base, 1), after=round(new, 1), unit=unit)
        return None

    # -- statistics ----------------------------------------------------------
    def stats(self, tank: Tank, now: float, current_distance: int | None) -> Stats:
        window = [s for s in self.samples if s[0] >= now - USAGE_WINDOW_DAYS * 86400]
        q = [(ts, _quantity(tank, d)) for ts, d in window]
        q = [(ts, v) for ts, (v, _u) in q if v is not None]
        unit = _quantity(tank, window[-1][1])[1] if window else None
        span = (q[-1][0] - q[0][0]) / 86400 if len(q) >= 2 else 0.0
        if len(q) < MIN_SAMPLES or span < MIN_SPAN_DAYS or unit is None:
            return Stats(None, unit, None, round(span, 2))
        cap = tank.usable_capacity() or 0
        rise = cap * REFILL_PCT / 100 if unit == "L" else REFILL_PCT
        # Split into segments at deliveries, then take each segment's net drop.
        segments, seg = [], [q[0][1]]
        for (_, a), (_, b) in zip(q, q[1:]):
            if b - a >= rise:
                segments.append(seg)
                seg = []
            seg.append(b)
        segments.append(seg)
        used = 0.0
        for seg in segments:
            if len(seg) >= 2:
                head, tail = seg[: min(3, len(seg))], seg[-min(3, len(seg)):]
                used += max(0.0, median(head) - median(tail))
        usage = used / span
        current = _quantity(tank, current_distance)[0] if current_distance is not None else q[-1][1]
        days = None
        floor = 0.1 if unit == "L" else 0.01
        if usage >= floor and current is not None:
            days = round(current / usage, 0)
        return Stats(round(usage, 2 if unit == "%" else 1), unit, days, round(span, 2))

    def last_refill(self) -> list | None:
        return self.refills[-1] if self.refills else None
