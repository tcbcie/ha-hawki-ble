"""Decoder for Magnus HAWKi BLE advertisements.

The HAWKi repeats its latest radar reading in the manufacturer-data AD structure
(type 0xFF) of every advertisement. The 10 bytes are bit-packed, not encrypted;
the two bytes BLE stacks report as the "company ID" are part of the payload.

Layout ported from Stu1983/hawki-pico (MIT), firmware/hawki_decode.py, itself a
port of the Magnus app's parser. Reverse-engineered: not an official Magnus API.
"""
from __future__ import annotations

from dataclasses import dataclass

NO_TARGET = 16383
NEARLY_EMPTY = 16382


@dataclass(frozen=True)
class HawkiReading:
    packet_type: int
    distance_mm: int | None  # None when the radar reports no target / nearly empty
    nearly_empty: bool
    no_target: bool
    sensor_clock: int | None  # device's own clock (unix s); unreliable if unsynced
    battery_pct: int | None
    battery_v: float | None
    temperature_c: int | None
    float_sensor: int | None
    error_status: int | None
    firmware: int | None
    payload: bytes


def _s7(v: int) -> int:
    return v - 128 if v >= 64 else v


def mfr_from_raw(raw: bytes | None) -> bytes | None:
    """Return the 0xFF AD payload (company ID included) from a raw advertisement."""
    if not raw:
        return None
    i = 0
    while i + 1 < len(raw):
        length = raw[i]
        if length == 0:
            break
        if raw[i + 1] == 0xFF:
            return bytes(raw[i + 2 : i + 1 + length])
        i += 1 + length
    return None


def decode(payload: bytes) -> HawkiReading | None:
    """Decode a 10-byte HAWKi payload. Returns None if it is not a known format."""
    d = bytes(payload)
    if len(d) < 9:
        return None
    pt = d[0] & 0x0F
    clock = level = temp = batt = err = fw = flt = None
    if pt <= 3:
        clock = ((d[4] & 0xF) << 28) | (d[3] << 20) | (d[2] << 12) | (d[1] << 4) | (d[0] >> 4)
        level = ((d[6] & 3) << 12) | (d[5] << 4) | (d[4] >> 4)
        if pt == 3:
            flt = (d[6] >> 2) & 3
            temp = _s7(((d[7] & 7) << 4) | (d[6] >> 4))
            batt = ((d[8] & 3) << 5) | (d[7] >> 3)
            err = d[8] >> 2
            fw = d[9] if len(d) > 9 else None
        else:
            temp = _s7(((d[7] & 1) << 6) | (d[6] >> 2))
            batt = d[7] >> 1
            err = d[8]
    elif pt == 4:
        level = ((d[3] & 3) << 12) | (d[2] << 4) | (d[1] >> 4)
        flt = (d[3] >> 2) & 3
        temp = _s7(((d[4] & 7) << 4) | (d[3] >> 4))
        batt = ((d[5] & 3) << 5) | (d[4] >> 3)
        err = d[5] >> 2
        fw = d[6]
    else:
        return None
    if batt is not None and batt > 100:
        return None
    no_target = level == NO_TARGET
    nearly_empty = level == NEARLY_EMPTY
    return HawkiReading(
        packet_type=pt,
        distance_mm=None if (no_target or nearly_empty) else level,
        nearly_empty=nearly_empty,
        no_target=no_target,
        sensor_clock=clock,
        battery_pct=batt,
        battery_v=None if batt is None else round(2 + 1.2 * batt / 100, 2),
        temperature_c=temp,
        float_sensor=flt,
        error_status=err,
        firmware=fw,
        payload=d,
    )


def level_pct(distance_mm: int | None, usable_depth_mm: float | None, offset_mm: float = 0) -> float | None:
    """Fill level: 100 % when the oil is at the sensor (minus offset), 0 % at the outlet."""
    if distance_mm is None or not usable_depth_mm:
        return None
    pct = (usable_depth_mm - (distance_mm - offset_mm)) / usable_depth_mm * 100
    return round(max(0.0, min(100.0, pct)), 1)


# Sensor clock before 2020 = not set yet (after activation or a battery change
# the HAWKi advertises placeholders with its clock near zero).
_CLOCK_SET = 1_577_836_800

STATUS_OPTIONS = ["ok", "no_target", "nearly_empty", "waiting", "error"]


def status_of(r: HawkiReading) -> str:
    """One plain-language state for the monitor."""
    if r.error_status:
        return "error"
    if r.nearly_empty:
        return "nearly_empty"
    if r.distance_mm is None:
        return "waiting" if (r.sensor_clock or 0) < _CLOCK_SET else "no_target"
    return "ok"
