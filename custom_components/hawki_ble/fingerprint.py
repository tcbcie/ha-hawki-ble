"""Reads, stores and compares the HAWKi firmware fingerprint (version + SHA-256)."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from .const import DATA_FINGERPRINT, DATA_HASH, DOMAIN, ISSUE_HASH
from .smp import Fingerprint, read_fingerprint

_LOGGER = logging.getLogger(__name__)


def signal(entry: ConfigEntry) -> str:
    return f"{DOMAIN}_fingerprint_{entry.entry_id}"


def hash_issue_id(entry: ConfigEntry) -> str:
    return f"{ISSUE_HASH}_{entry.entry_id}"


def decide_hash(acknowledged: str | None, seen: str | None) -> str:
    """'none', 'accept' (first baseline), 'clear' or 'raise'."""
    if not seen:
        return "none"
    if acknowledged is None:
        return "accept"
    return "clear" if seen == acknowledged else "raise"


class FingerprintReader:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass, self.entry = hass, entry
        self._lock = asyncio.Lock()

    async def async_read(self) -> dict[str, Any]:
        """Connect briefly, read the fingerprint, store it and compare with the baseline."""
        address = self.entry.unique_id
        async with self._lock:
            device = bluetooth.async_ble_device_from_address(self.hass, address, connectable=True)
            if device is None:
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="not_connectable",
                    translation_placeholders={"address": address},
                )
            client = await establish_connection(BleakClientWithServiceCache, device, self.entry.title, max_attempts=3)
            try:
                fp: Fingerprint = await read_fingerprint(client)
            except Exception as err:
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="read_failed",
                    translation_placeholders={"error": str(err)},
                ) from err
            finally:
                await client.disconnect()  # free the monitor for the Magnus app straight away
        record = {**fp.as_dict(), "read_at": dt_util.utcnow().isoformat()}
        self.store(record)
        return record

    @callback
    def store(self, record: dict[str, Any]) -> None:
        data = {**self.entry.data, DATA_FINGERPRINT: record}
        action = decide_hash(data.get(DATA_HASH), record.get("hash"))
        if action == "accept":
            data[DATA_HASH] = record["hash"]
        self.hass.config_entries.async_update_entry(self.entry, data=data)
        if action == "clear":
            ir.async_delete_issue(self.hass, DOMAIN, hash_issue_id(self.entry))
        elif action == "raise":
            old = self.entry.data.get(DATA_HASH) or ""
            ir.async_create_issue(
                self.hass, DOMAIN, hash_issue_id(self.entry),
                is_fixable=True, is_persistent=False, severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_HASH,
                translation_placeholders={
                    "name": self.entry.title, "old": old[:12], "new": record["hash"][:12],
                    "version": str(record.get("version")),
                },
                data={"entry_id": self.entry.entry_id, "kind": "hash", "value": record["hash"], "old": old},
            )
        _LOGGER.info("HAWKi %s firmware fingerprint: version %s, sha256 %s",
                     self.entry.unique_id, record.get("version"), record.get("hash"))
        async_dispatcher_send(self.hass, signal(self.entry))
