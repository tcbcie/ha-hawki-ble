"""Button to read the HAWKi firmware fingerprint over Bluetooth."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HawkiConfigEntry
from .const import DOMAIN


async def async_setup_entry(
    hass: HomeAssistant, entry: HawkiConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([ReadFingerprintButton(hass, entry)])


class ReadFingerprintButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "read_fingerprint"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hass: HomeAssistant, entry: HawkiConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.unique_id}-read_fingerprint"
        self._attr_device_info = DeviceInfo(connections={(CONNECTION_BLUETOOTH, entry.unique_id)})

    async def async_press(self) -> None:
        await self.hass.data[DOMAIN][self._entry.entry_id].reader.async_read()
