"""Sensors for the Magnus HAWKi."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from homeassistant.components.bluetooth.passive_update_processor import (
    PassiveBluetoothDataProcessor,
    PassiveBluetoothDataUpdate,
    PassiveBluetoothEntityKey,
    PassiveBluetoothProcessorEntity,
)
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfElectricPotential,
    UnitOfLength,
    UnitOfTemperature,
    UnitOfVolume,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import HawkiConfigEntry
from .const import DATA_FINGERPRINT, DATA_HASH, DOMAIN, MANUFACTURER, MODEL
from .coordinator import HawkiUpdate
from .decode import STATUS_OPTIONS, status_of
from .fingerprint import signal
from .options import tank_from_options
from .tank import LINEAR

# Icons live in icons.json (state/range aware), keyed by translation_key.
D = SensorEntityDescription
DESCRIPTIONS: dict[str, SensorEntityDescription] = {
    d.key: d
    for d in (
        D(key="status", translation_key="status", device_class=SensorDeviceClass.ENUM, options=STATUS_OPTIONS),
        D(key="volume", translation_key="volume", device_class=SensorDeviceClass.VOLUME_STORAGE,
          native_unit_of_measurement=UnitOfVolume.LITERS, state_class=SensorStateClass.MEASUREMENT,
          suggested_display_precision=0),
        D(key="level", translation_key="level", native_unit_of_measurement=PERCENTAGE,
          state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=0),
        D(key="days_to_empty", translation_key="days_to_empty", device_class=SensorDeviceClass.DURATION,
          native_unit_of_measurement="d", suggested_display_precision=0),
        D(key="usage", translation_key="usage", state_class=SensorStateClass.MEASUREMENT,
          native_unit_of_measurement="L/d", suggested_display_precision=1),
        D(key="distance", translation_key="distance", device_class=SensorDeviceClass.DISTANCE,
          native_unit_of_measurement=UnitOfLength.MILLIMETERS, state_class=SensorStateClass.MEASUREMENT),
        D(key="oil_depth", translation_key="oil_depth", device_class=SensorDeviceClass.DISTANCE,
          native_unit_of_measurement=UnitOfLength.MILLIMETERS, state_class=SensorStateClass.MEASUREMENT,
          entity_category=EntityCategory.DIAGNOSTIC, entity_registry_enabled_default=False),
        D(key="capacity", translation_key="capacity", device_class=SensorDeviceClass.VOLUME_STORAGE,
          native_unit_of_measurement=UnitOfVolume.LITERS, suggested_display_precision=0,
          entity_category=EntityCategory.DIAGNOSTIC),
        D(key="temperature", device_class=SensorDeviceClass.TEMPERATURE,
          native_unit_of_measurement=UnitOfTemperature.CELSIUS, state_class=SensorStateClass.MEASUREMENT,
          entity_category=EntityCategory.DIAGNOSTIC),
        D(key="battery", device_class=SensorDeviceClass.BATTERY, native_unit_of_measurement=PERCENTAGE,
          state_class=SensorStateClass.MEASUREMENT, entity_category=EntityCategory.DIAGNOSTIC),
        D(key="battery_voltage", translation_key="battery_voltage", device_class=SensorDeviceClass.VOLTAGE,
          native_unit_of_measurement=UnitOfElectricPotential.VOLT, state_class=SensorStateClass.MEASUREMENT,
          entity_category=EntityCategory.DIAGNOSTIC, entity_registry_enabled_default=False),
        D(key="last_reading", translation_key="last_reading", device_class=SensorDeviceClass.TIMESTAMP),
        D(key="signal_strength", device_class=SensorDeviceClass.SIGNAL_STRENGTH,
          native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT, state_class=SensorStateClass.MEASUREMENT,
          entity_category=EntityCategory.DIAGNOSTIC, entity_registry_enabled_default=False),
    )
}


def _key(k: str) -> PassiveBluetoothEntityKey:
    return PassiveBluetoothEntityKey(k, None)


def to_data_update(entry: HawkiConfigEntry, name: str, update: HawkiUpdate | None) -> PassiveBluetoothDataUpdate:
    if update is None:
        return PassiveBluetoothDataUpdate()
    r = update.reading
    tank = tank_from_options(entry.options)
    descs = dict(DESCRIPTIONS)
    values: dict[str, object] = {
        "status": status_of(r),
        "distance": r.distance_mm,
        "temperature": r.temperature_c,
        "battery": r.battery_pct,
        "battery_voltage": r.battery_v,
        "last_reading": update.received,
        "signal_strength": update.rssi,
    }
    if tank.is_complete():
        # With a tank set up, litres/% are what matter: tuck the raw distance away.
        descs["distance"] = replace(DESCRIPTIONS["distance"], entity_category=EntityCategory.DIAGNOSTIC)
        res = tank.evaluate(r.distance_mm, r.nearly_empty)
        values["level"] = res.level_pct
        if tank.shape != LINEAR:
            values["oil_depth"] = res.depth_mm
        if res.capacity_l:
            values["volume"] = res.remaining_l
            values["capacity"] = res.capacity_l
        stats = update.stats
        if stats is not None and stats.unit:
            if stats.unit == "%":
                descs["usage"] = replace(DESCRIPTIONS["usage"], native_unit_of_measurement="%/d",
                                         suggested_display_precision=2)
            values["usage"] = stats.usage_per_day
            values["days_to_empty"] = stats.days_to_empty
    device = DeviceInfo(
        name=name, manufacturer=MANUFACTURER, model=MODEL,
        sw_version=None if r.firmware is None else str(r.firmware),
    )
    return PassiveBluetoothDataUpdate(
        devices={None: device},
        entity_descriptions={_key(k): descs[k] for k in values},
        entity_data={_key(k): v for k, v in values.items()},
    )


async def async_setup_entry(
    hass: HomeAssistant, entry: HawkiConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    _fix_categories(hass, entry)
    processor = PassiveBluetoothDataProcessor(lambda u: to_data_update(entry, entry.title, u))
    entry.async_on_unload(processor.async_add_entities_listener(HawkiSensor, async_add_entities))
    entry.async_on_unload(entry.runtime_data.async_register_processor(processor, SensorEntityDescription))
    async_add_entities([FirmwareFingerprintSensor(entry)])


def _fix_categories(hass: HomeAssistant, entry: HawkiConfigEntry) -> None:
    """The entity registry keeps an entity's first category. Where ours has changed
    (Distance moves to Diagnostics once a tank is set up; Temperature since v0.5),
    drop the registry entry so it is recreated with the same entity ID and history."""
    registry = er.async_get(hass)
    tank_set = tank_from_options(entry.options).is_complete()
    wanted = {
        "distance": EntityCategory.DIAGNOSTIC if tank_set else None,
        "temperature": EntityCategory.DIAGNOSTIC,
    }
    for key, category in wanted.items():
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry.unique_id}-{key}")
        if entity_id and (reg := registry.async_get(entity_id)) and reg.entity_category != category:
            registry.async_remove(entity_id)


class FirmwareFingerprintSensor(SensorEntity):
    """Short SHA-256 of the running firmware, as last read over Bluetooth."""

    _attr_has_entity_name = True
    _attr_translation_key = "firmware_fingerprint"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_should_poll = False

    def __init__(self, entry: HawkiConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.unique_id}-firmware_fingerprint"
        self._attr_device_info = DeviceInfo(connections={(CONNECTION_BLUETOOTH, entry.unique_id)})

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, signal(self._entry), self.async_write_ha_state))

    @property
    def _record(self) -> dict:
        return self._entry.data.get(DATA_FINGERPRINT) or {}

    @property
    def native_value(self) -> str | None:
        h = self._record.get("hash")
        return h[:12] if h else None

    @property
    def extra_state_attributes(self) -> dict:
        r = self._record
        return {
            "sha256": r.get("hash"),
            "version": r.get("version"),
            "device_info_firmware": r.get("dis_firmware"),
            "hawki_firmware": r.get("hawki_firmware"),
            "read_at": r.get("read_at"),
            "accepted_sha256": self._entry.data.get(DATA_HASH),
            "images": r.get("images"),
        }


class HawkiSensor(PassiveBluetoothProcessorEntity[PassiveBluetoothDataProcessor], SensorEntity):
    """A HAWKi sensor."""

    @property
    def native_value(self):
        value = self.processor.entity_data.get(self.entity_key)
        if self.entity_key.key == "last_reading" and isinstance(value, str):
            return dt_util.parse_datetime(value)  # restored after a restart
        return value

    @property
    def available(self) -> bool:
        # Keep the timestamp and last level visible while the monitor is briefly out of range.
        return super().available or self.entity_key.key in ("last_reading",)
