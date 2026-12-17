"""Binary sensors for the Magnus HAWKi."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.components.bluetooth.passive_update_processor import (
    PassiveBluetoothDataProcessor,
    PassiveBluetoothDataUpdate,
    PassiveBluetoothEntityKey,
    PassiveBluetoothProcessorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HawkiConfigEntry
from .const import BATTERY_LOW_V, CONF_LOW_LEVEL, DEFAULT_LOW_LEVEL, MANUFACTURER, MODEL
from .coordinator import HawkiUpdate
from .options import tank_from_options

# Icons in icons.json.
LOW_OIL = BinarySensorEntityDescription(key="low_oil", translation_key="low_oil")
PROBLEM = BinarySensorEntityDescription(
    key="problem", translation_key="problem", device_class=BinarySensorDeviceClass.PROBLEM,
    entity_category=EntityCategory.DIAGNOSTIC,
)
NEARLY_EMPTY = BinarySensorEntityDescription(key="nearly_empty", translation_key="nearly_empty")
# device_class BATTERY: on = low. Warns before the Magnus app's own "bad" (2.74 V), with time to order a cell.
BATTERY_LOW = BinarySensorEntityDescription(
    key="battery_low", translation_key="battery_low", device_class=BinarySensorDeviceClass.BATTERY,
)
DESCS = {d.key: d for d in (LOW_OIL, PROBLEM, NEARLY_EMPTY, BATTERY_LOW)}


def battery_low(volts: float | None) -> bool | None:
    return None if volts is None else volts <= BATTERY_LOW_V


def low_oil(level_pct: float | None, threshold: float) -> bool | None:
    return None if level_pct is None else level_pct <= threshold


def _to_update(
    update: HawkiUpdate | None, name: str = "HAWKi", options: Mapping[str, Any] | None = None
) -> PassiveBluetoothDataUpdate:
    if update is None:
        return PassiveBluetoothDataUpdate()
    r = update.reading
    options = options or {}
    values: dict[str, bool | None] = {
        "problem": bool(r.no_target or r.error_status),
        "nearly_empty": r.nearly_empty,
        "battery_low": battery_low(r.battery_v),
    }
    tank = tank_from_options(options)
    if tank.is_complete():
        level = tank.evaluate(r.distance_mm, r.nearly_empty).level_pct
        values["low_oil"] = low_oil(level, options.get(CONF_LOW_LEVEL, DEFAULT_LOW_LEVEL))
    return PassiveBluetoothDataUpdate(
        devices={None: DeviceInfo(name=name, manufacturer=MANUFACTURER, model=MODEL)},
        entity_descriptions={PassiveBluetoothEntityKey(k, None): DESCS[k] for k in values},
        entity_data={PassiveBluetoothEntityKey(k, None): v for k, v in values.items()},
    )


async def async_setup_entry(
    hass: HomeAssistant, entry: HawkiConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    processor = PassiveBluetoothDataProcessor(lambda u: _to_update(u, entry.title, entry.options))
    entry.async_on_unload(processor.async_add_entities_listener(HawkiBinarySensor, async_add_entities))
    entry.async_on_unload(entry.runtime_data.async_register_processor(processor, BinarySensorEntityDescription))


class HawkiBinarySensor(PassiveBluetoothProcessorEntity[PassiveBluetoothDataProcessor], BinarySensorEntity):
    @property
    def is_on(self) -> bool | None:
        return self.processor.entity_data.get(self.entity_key)
