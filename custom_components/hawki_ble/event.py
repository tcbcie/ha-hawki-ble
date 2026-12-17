"""Delivery (refill) event for the Magnus HAWKi."""
from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HawkiConfigEntry
from .history import Refill
from .runtime import refill_signal

EVENT_REFILL = "refill"


async def async_setup_entry(
    hass: HomeAssistant, entry: HawkiConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([DeliveryEvent(entry)])


def refill_attributes(refill: Refill) -> dict:
    unit = {"L": "litres", "%": "percent", "mm": "mm"}[refill.unit]
    return {"before": refill.before, "after": refill.after, "added": refill.added, "unit": unit}


class DeliveryEvent(EventEntity):
    """Fires when the level jumps up: an oil delivery."""

    _attr_has_entity_name = True
    _attr_translation_key = "delivery"
    _attr_event_types = [EVENT_REFILL]

    def __init__(self, entry: HawkiConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.unique_id}-delivery"
        self._attr_device_info = DeviceInfo(connections={(CONNECTION_BLUETOOTH, entry.unique_id)})

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(self.hass, refill_signal(self._entry), self._on_refill))

    @callback
    def _on_refill(self, refill: Refill) -> None:
        self._trigger_event(EVENT_REFILL, refill_attributes(refill))
        self.async_write_ha_state()
