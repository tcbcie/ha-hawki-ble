"""Magnus HAWKi oil tank monitor, read locally from its Bluetooth advertisements.

Listens passively through any Home Assistant Bluetooth adapter or ESPHome
proxy. Nothing connects to the monitor (except the optional, user-pressed
firmware fingerprint read), so its battery and the Magnus app are unaffected.
The advertisement format is reverse-engineered, not an official API.
"""
from __future__ import annotations

import logging

from homeassistant.components.bluetooth import (
    BluetoothScanningMode,
    async_set_fallback_availability_interval,
)
from homeassistant.components.bluetooth.passive_update_processor import (
    PassiveBluetoothProcessorCoordinator,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .fingerprint import hash_issue_id
from .firmware import FirmwareWatcher, issue_id
from .runtime import STORAGE_VERSION, HawkiRuntime

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON, Platform.EVENT]

# The monitor advertises every few seconds; mark it unavailable after an hour of silence.
_FALLBACK_AVAILABILITY = 60 * 60

type HawkiConfigEntry = ConfigEntry[PassiveBluetoothProcessorCoordinator]


def get_runtime(hass: HomeAssistant, entry: ConfigEntry) -> HawkiRuntime:
    return hass.data[DOMAIN][entry.entry_id]


async def async_setup_entry(hass: HomeAssistant, entry: HawkiConfigEntry) -> bool:
    address = entry.unique_id
    assert address is not None
    rt = await HawkiRuntime.async_create(hass, entry)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = rt

    async def _reread() -> None:
        try:
            await rt.reader.async_read()
        except Exception as err:  # noqa: BLE001 - background; the user can press the button
            _LOGGER.warning("HAWKi %s: could not read the firmware fingerprint after an update: %s", address, err)

    rt.watcher = FirmwareWatcher(
        hass, entry,
        on_change=lambda: entry.async_create_background_task(hass, _reread(), "hawki_fingerprint"),
    )

    async_set_fallback_availability_interval(hass, address, _FALLBACK_AVAILABILITY)
    entry.runtime_data = PassiveBluetoothProcessorCoordinator(
        hass,
        _LOGGER,
        address=address,
        mode=BluetoothScanningMode.PASSIVE,
        update_method=rt.handle,
        connectable=False,
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.runtime_data.async_start())
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HawkiConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok and (rt := hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)) is not None:
        await rt.async_flush()
    return ok


async def async_remove_entry(hass: HomeAssistant, entry: HawkiConfigEntry) -> None:
    ir.async_delete_issue(hass, DOMAIN, issue_id(entry))
    ir.async_delete_issue(hass, DOMAIN, hash_issue_id(entry))
    await Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}").async_remove()
