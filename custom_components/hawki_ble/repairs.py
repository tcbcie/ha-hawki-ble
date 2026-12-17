"""Repair flows: confirm the readings are still right after a firmware change.

Two issues share this file:
- firmware_changed: the version byte in the broadcast changed.
- fingerprint_changed: the firmware SHA-256 read over Bluetooth changed.
Confirming records the new value as accepted; the repairs manager then removes the issue.
"""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult

from .const import DATA_FIRMWARE, DATA_HASH, TESTED_FIRMWARE


class FirmwareConfirmFlow(RepairsFlow):
    def __init__(self, entry_id: str, key: str, value: Any, placeholders: dict[str, str]) -> None:
        self._entry_id, self._key, self._value, self._placeholders = entry_id, key, value, placeholders

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        if user_input is not None:
            entry = self.hass.config_entries.async_get_entry(self._entry_id)
            if entry is not None:
                self.hass.config_entries.async_update_entry(entry, data={**entry.data, self._key: self._value})
            return self.async_create_entry(data={})
        return self.async_show_form(step_id="confirm", data_schema=vol.Schema({}),
                                    description_placeholders=self._placeholders)


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, Any] | None
) -> RepairsFlow:
    assert data is not None
    tested = ", ".join(map(str, TESTED_FIRMWARE))
    if data.get("kind") == "hash":
        value = str(data["value"])
        return FirmwareConfirmFlow(data["entry_id"], DATA_HASH, value, {
            "new": value[:12], "old": str(data.get("old") or "")[:12] or "unknown", "tested": tested,
        })
    firmware = int(data["firmware"])
    return FirmwareConfirmFlow(data["entry_id"], DATA_FIRMWARE, firmware, {"new": str(firmware), "tested": tested})
