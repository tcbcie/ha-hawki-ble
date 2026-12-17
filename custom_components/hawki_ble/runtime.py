"""Per-entry runtime state: parser, reading history (persisted), fingerprint reader."""
from __future__ import annotations

from dataclasses import dataclass, field
import logging
from typing import Any

from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import HawkiParser, HawkiUpdate
from .fingerprint import FingerprintReader
from .firmware import FirmwareWatcher
from .history import History, Refill
from .options import tank_from_options

_LOGGER = logging.getLogger(__name__)
STORAGE_VERSION = 1
SAVE_DELAY = 60


def refill_signal(entry: ConfigEntry) -> str:
    return f"{DOMAIN}_refill_{entry.entry_id}"


@dataclass
class HawkiRuntime:
    hass: HomeAssistant
    entry: ConfigEntry
    store: Store
    history: History
    parser: HawkiParser
    reader: FingerprintReader
    watcher: FirmwareWatcher | None = None
    last_info: BluetoothServiceInfoBleak | None = None
    last_update: HawkiUpdate | None = None
    extras: dict[str, Any] = field(default_factory=dict)

    @classmethod
    async def async_create(cls, hass: HomeAssistant, entry: ConfigEntry) -> HawkiRuntime:
        store: Store = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        history = History(await store.async_load())
        parser = HawkiParser(history.last_key, history.last_received)
        return cls(hass, entry, store, history, parser, FingerprintReader(hass, entry))

    @callback
    def handle(self, info: BluetoothServiceInfoBleak) -> HawkiUpdate | None:
        """Bluetooth update method: decode, record history, attach statistics."""
        self.last_info = info
        update = self.parser.update(info)
        if update is None:
            return None
        r = update.reading
        if self.watcher is not None:
            self.watcher.check(r.firmware)
        tank = tank_from_options(self.entry.options)
        if update.is_new:
            self.history.last_key = self.parser.last_key
            self.history.last_received = self.parser.last_received
            self.history.last_payload = r.payload.hex()
            if r.distance_mm is not None:
                refill = self.history.add(update.received.timestamp(), r.distance_mm, tank)
                if refill is not None:
                    self._announce(refill)
            self.store.async_delay_save(self.history.as_dict, SAVE_DELAY)
        update.stats = self.history.stats(tank, dt_util.utcnow().timestamp(), r.distance_mm)
        self.last_update = update
        return update

    @callback
    def _announce(self, refill: Refill) -> None:
        _LOGGER.info("HAWKi %s: delivery detected, %s -> %s %s",
                     self.entry.unique_id, refill.before, refill.after, refill.unit)
        async_dispatcher_send(self.hass, refill_signal(self.entry), refill)

    async def async_flush(self) -> None:
        await self.store.async_save(self.history.as_dict())
