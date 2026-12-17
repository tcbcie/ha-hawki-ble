"""Watches the HAWKi's firmware version and raises a repair when it changes.

A Magnus app update could change the advertisement layout the decoder relies on.
The version in each advert is compared with the one the user has accepted
(stored in the config entry). On a change a repair issue asks them to check the
readings against the Magnus app and confirm; confirming records the new version.
"""
from __future__ import annotations

from collections.abc import Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir

from .const import DATA_FIRMWARE, DOMAIN, ISSUE_FIRMWARE, TESTED_FIRMWARE


def issue_id(entry: ConfigEntry) -> str:
    return f"{ISSUE_FIRMWARE}_{entry.entry_id}"


def decide(acknowledged: int | None, seen: int | None) -> str:
    """Return 'none', 'accept' (record silently), 'clear' or 'raise'."""
    if seen is None:
        return "none"
    if acknowledged is None:
        return "accept" if seen in TESTED_FIRMWARE else "raise"
    return "clear" if seen == acknowledged else "raise"


class FirmwareWatcher:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, on_change: Callable[[], None] | None = None) -> None:
        self.hass, self.entry = hass, entry
        self._on_change = on_change  # e.g. re-read the firmware fingerprint
        self._last_checked: int | None = None

    @callback
    def check(self, seen: int | None) -> None:
        if seen is None or seen == self._last_checked:
            return  # adverts repeat every few seconds; act once per version seen
        previous = self._last_checked
        self._last_checked = seen
        if previous is not None and self._on_change is not None:
            self._on_change()  # the version changed while running: an update just happened
        acknowledged = self.entry.data.get(DATA_FIRMWARE)
        action = decide(acknowledged, seen)
        if action == "accept":
            self.hass.config_entries.async_update_entry(self.entry, data={**self.entry.data, DATA_FIRMWARE: seen})
        elif action == "clear":
            ir.async_delete_issue(self.hass, DOMAIN, issue_id(self.entry))
        elif action == "raise":
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id(self.entry),
                is_fixable=True,
                is_persistent=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_FIRMWARE,
                translation_placeholders={
                    "name": self.entry.title,
                    "old": "unknown" if acknowledged is None else str(acknowledged),
                    "new": str(seen),
                    "tested": ", ".join(str(v) for v in TESTED_FIRMWARE),
                },
                data={"entry_id": self.entry.entry_id, "firmware": seen},
            )
