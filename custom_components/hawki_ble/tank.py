"""Tank geometry: turns the radar distance into level % and litres.

All lengths in millimetres (internal dimensions), volumes in litres.
The sensor sits `offset` mm above the top of the tank's inside; the radar
distance `d` runs from the sensor to the oil, so the oil depth is
    h = height - (d - offset)
Oil below the outlet pipe (`outlet` mm above the bottom) can't be drawn off,
so "remaining" and "level" count only the oil above it.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

LINEAR = "linear"
RECTANGULAR = "rectangular"
VERTICAL_CYLINDER = "vertical_cylinder"
HORIZONTAL_CYLINDER = "horizontal_cylinder"
SHAPES = [RECTANGULAR, VERTICAL_CYLINDER, HORIZONTAL_CYLINDER, LINEAR]


@dataclass(frozen=True)
class TankResult:
    level_pct: float | None
    remaining_l: float | None
    capacity_l: float | None
    depth_mm: float | None  # oil depth above the tank bottom


def _hcyl_area(r: float, h: float) -> float:
    """Cross-section area of a horizontal cylinder filled to depth h (mm²)."""
    h = max(0.0, min(2 * r, h))
    return r * r * math.acos((r - h) / r) - (r - h) * math.sqrt(max(0.0, 2 * r * h - h * h))


@dataclass(frozen=True)
class Tank:
    shape: str = LINEAR
    offset: float = 0
    outlet: float = 0
    height: float | None = None  # rectangular / vertical cylinder; linear = usable depth
    length: float | None = None  # rectangular / horizontal cylinder
    width: float | None = None  # rectangular
    diameter: float | None = None  # cylinders
    capacity: float | None = None  # linear only (usable litres)

    @property
    def inner_height(self) -> float | None:
        if self.shape == HORIZONTAL_CYLINDER:
            return self.diameter
        return self.height

    def is_complete(self) -> bool:
        need = {
            LINEAR: (self.height,),
            RECTANGULAR: (self.length, self.width, self.height),
            VERTICAL_CYLINDER: (self.diameter, self.height),
            HORIZONTAL_CYLINDER: (self.diameter, self.length),
        }.get(self.shape, (None,))
        return all(v and v > 0 for v in need)

    def volume_at(self, h: float) -> float:
        """Litres held when the oil is h mm deep (shaped tanks)."""
        H = self.inner_height or 0
        h = max(0.0, min(H, h))
        if self.shape == RECTANGULAR:
            mm3 = self.length * self.width * h
        elif self.shape == VERTICAL_CYLINDER:
            mm3 = math.pi * (self.diameter / 2) ** 2 * h
        elif self.shape == HORIZONTAL_CYLINDER:
            mm3 = _hcyl_area(self.diameter / 2, h) * self.length
        else:
            raise ValueError(self.shape)
        return mm3 / 1e6

    def usable_capacity(self) -> float | None:
        if not self.is_complete():
            return None
        if self.shape == LINEAR:
            return self.capacity
        return round(self.volume_at(self.inner_height) - self.volume_at(self.outlet), 1)

    def evaluate(self, distance_mm: float | None, nearly_empty: bool = False) -> TankResult:
        if not self.is_complete():
            return TankResult(None, None, None, None)
        cap = self.usable_capacity()
        H = self.inner_height
        if nearly_empty:
            h = self.outlet if self.shape != LINEAR else 0
        elif distance_mm is None:
            return TankResult(None, None, cap, None)
        else:
            h = max(0.0, min(H, H - (distance_mm - self.offset)))
        if self.shape == LINEAR:
            pct = h / H * 100
            rem = None if cap is None else cap * pct / 100
        else:
            rem = max(0.0, self.volume_at(h) - self.volume_at(self.outlet))
            pct = rem / cap * 100 if cap else None
        return TankResult(
            level_pct=None if pct is None else round(max(0.0, min(100.0, pct)), 1),
            remaining_l=None if rem is None else round(rem, 1),
            capacity_l=cap,
            depth_mm=round(h),
        )
