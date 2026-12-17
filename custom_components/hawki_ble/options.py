"""Builds the tank model from a config entry's options."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .const import (
    CONF_CAPACITY, CONF_DEPTH, CONF_DIAMETER, CONF_HEIGHT, CONF_LENGTH, CONF_OFFSET,
    CONF_OUTLET, CONF_SHAPE, CONF_WIDTH,
)
from .tank import LINEAR, Tank


def tank_from_options(opts: Mapping[str, Any]) -> Tank:
    shape = opts.get(CONF_SHAPE) or LINEAR
    if shape == LINEAR:
        return Tank(shape=LINEAR, offset=opts.get(CONF_OFFSET) or 0,
                    height=opts.get(CONF_DEPTH), capacity=opts.get(CONF_CAPACITY))
    return Tank(
        shape=shape,
        offset=opts.get(CONF_OFFSET) or 0,
        outlet=opts.get(CONF_OUTLET) or 0,
        height=opts.get(CONF_HEIGHT),
        length=opts.get(CONF_LENGTH),
        width=opts.get(CONF_WIDTH),
        diameter=opts.get(CONF_DIAMETER),
    )
