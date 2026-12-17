"""Config flow for the Magnus HAWKi (local BLE).

Setup and Configure both ask for the tank shape first, then only the
dimensions that shape needs.
"""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_discovered_service_info,
)
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import (
    CONF_CAPACITY, CONF_DEPTH, CONF_DIAMETER, CONF_HEIGHT, CONF_LENGTH, CONF_LOW_LEVEL, CONF_OFFSET,
    CONF_OUTLET, CONF_SHAPE, CONF_WIDTH, DEFAULT_LOW_LEVEL, DOMAIN, SERVICE_UUID,
)
from .options import tank_from_options
from .tank import HORIZONTAL_CYLINDER, LINEAR, RECTANGULAR, SHAPES, VERTICAL_CYLINDER


def _is_hawki(info: BluetoothServiceInfoBleak) -> bool:
    return SERVICE_UUID in [u.lower() for u in info.service_uuids]


def _title(info: BluetoothServiceInfoBleak) -> str:
    return f"HAWKi {info.address.replace(':', '')[-4:].upper()}"


def _box(unit: str, minimum: float = 0) -> NumberSelector:
    return NumberSelector(NumberSelectorConfig(min=minimum, step="any", mode=NumberSelectorMode.BOX,
                                               unit_of_measurement=unit))


SHAPE_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_SHAPE, default=RECTANGULAR): SelectSelector(
            SelectSelectorConfig(options=SHAPES, mode=SelectSelectorMode.LIST, translation_key=CONF_SHAPE)
        )
    }
)

# Fields per shape: (key, unit, required, minimum)
_FIELDS: dict[str, list[tuple[str, str, bool, float]]] = {
    RECTANGULAR: [(CONF_LENGTH, "mm", True, 1), (CONF_WIDTH, "mm", True, 1), (CONF_HEIGHT, "mm", True, 1),
                  (CONF_OUTLET, "mm", False, 0), (CONF_OFFSET, "mm", False, 0)],
    VERTICAL_CYLINDER: [(CONF_DIAMETER, "mm", True, 1), (CONF_HEIGHT, "mm", True, 1),
                        (CONF_OUTLET, "mm", False, 0), (CONF_OFFSET, "mm", False, 0)],
    HORIZONTAL_CYLINDER: [(CONF_DIAMETER, "mm", True, 1), (CONF_LENGTH, "mm", True, 1),
                          (CONF_OUTLET, "mm", False, 0), (CONF_OFFSET, "mm", False, 0)],
    LINEAR: [(CONF_DEPTH, "mm", False, 1), (CONF_CAPACITY, "L", False, 1), (CONF_OFFSET, "mm", False, 0)],
}


def dims_schema(shape: str) -> vol.Schema:
    schema: dict[Any, Any] = {}
    for key, unit, required, minimum in _FIELDS[shape]:
        if required:
            schema[vol.Required(key)] = _box(unit, minimum)
        elif key in (CONF_OUTLET, CONF_OFFSET):
            schema[vol.Optional(key, default=0)] = _box(unit, minimum)
        else:
            schema[vol.Optional(key)] = _box(unit, minimum)
    return vol.Schema(schema)


def validate_dims(shape: str, dims: dict[str, Any]) -> dict[str, str]:
    """Return form errors, or {} if the dimensions make a usable tank."""
    tank = tank_from_options({CONF_SHAPE: shape, **dims})
    if shape == LINEAR:
        return {}
    height = tank.inner_height or 0
    if (dims.get(CONF_OUTLET) or 0) >= height:
        return {CONF_OUTLET: "outlet_too_high"}
    if not (tank.usable_capacity() or 0) > 0:
        return {"base": "no_capacity"}
    return {}


REVIEW_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_LOW_LEVEL, default=DEFAULT_LOW_LEVEL): NumberSelector(
            NumberSelectorConfig(min=5, max=90, step=1, mode=NumberSelectorMode.SLIDER, unit_of_measurement="%")
        )
    }
)


def review_placeholders(tank) -> dict[str, str]:
    """Text for the review step: what the dimensions add up to."""
    cap = tank.usable_capacity() if tank.is_complete() else None
    if cap:
        summary = f"Usable capacity: **{cap:,.0f} L**"
        if tank.shape != LINEAR and tank.outlet:
            summary += f" (excluding {tank.volume_at(tank.outlet):,.0f} L below the outlet)"
    elif tank.is_complete():
        summary = "No capacity entered: Level (%) will be shown, but not litres."
    else:
        summary = "No tank dimensions entered: only the distance to the oil will be shown."
    return {"summary": summary}


class _TankSteps:
    """Shape, dimensions, then review (capacity + low-oil threshold); shared by setup and Configure."""

    _shape: str
    _existing: dict[str, Any]
    _dims: dict[str, Any]

    async def async_step_shape(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._shape = user_input[CONF_SHAPE]
            return await self.async_step_dimensions()
        schema = self.add_suggested_values_to_schema(SHAPE_SCHEMA, self._existing)  # type: ignore[attr-defined]
        return self.async_show_form(step_id="shape", data_schema=schema)  # type: ignore[attr-defined]

    async def async_step_dimensions(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = validate_dims(self._shape, user_input)
            if not errors:
                self._dims = {CONF_SHAPE: self._shape, **user_input}
                return await self.async_step_review()
        prev = user_input or (self._existing if self._existing.get(CONF_SHAPE, LINEAR) == self._shape else {})
        schema = self.add_suggested_values_to_schema(dims_schema(self._shape), prev)  # type: ignore[attr-defined]
        return self.async_show_form(  # type: ignore[attr-defined]
            step_id="dimensions", data_schema=schema, errors=errors,
            description_placeholders={"shape": self._shape.replace("_", " ")},
        )

    async def async_step_review(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the calculated capacity and ask for the low-oil threshold."""
        if user_input is not None:
            return self._finish({**self._dims, **user_input})
        tank = tank_from_options(self._dims)
        schema = self.add_suggested_values_to_schema(  # type: ignore[attr-defined]
            REVIEW_SCHEMA, {CONF_LOW_LEVEL: self._existing.get(CONF_LOW_LEVEL, DEFAULT_LOW_LEVEL)}
        )
        return self.async_show_form(  # type: ignore[attr-defined]
            step_id="review", data_schema=schema, description_placeholders=review_placeholders(tank),
        )

    def _finish(self, options: dict[str, Any]) -> ConfigFlowResult:  # pragma: no cover - overridden
        raise NotImplementedError


class HawkiConfigFlow(_TankSteps, ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._devices: dict[str, str] = {}
        self._title: str | None = None
        self._shape = RECTANGULAR
        self._existing = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> HawkiOptionsFlow:
        return HawkiOptionsFlow()

    async def async_step_bluetooth(self, discovery_info: BluetoothServiceInfoBleak) -> ConfigFlowResult:
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        if not _is_hawki(discovery_info):
            return self.async_abort(reason="not_supported")
        self._title = _title(discovery_info)
        self.context["title_placeholders"] = {"name": self._title}
        return await self.async_step_shape()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            await self.async_set_unique_id(address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            self._title = self._devices[address].split(" (")[0]
            return await self.async_step_shape()
        current = self._async_current_ids(include_ignore=False)
        for info in async_discovered_service_info(self.hass, connectable=False):
            if info.address not in current and _is_hawki(info):
                self._devices[info.address] = f"{_title(info)} ({info.address})"
        if not self._devices:
            return self.async_abort(reason="no_devices_found")
        return self.async_show_form(step_id="user", data_schema=vol.Schema({vol.Required(CONF_ADDRESS): vol.In(self._devices)}))

    def _finish(self, options: dict[str, Any]) -> ConfigFlowResult:
        return self.async_create_entry(title=self._title or "HAWKi", data={}, options=options)


class HawkiOptionsFlow(_TankSteps, OptionsFlowWithReload):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        self._existing = dict(self.config_entry.options)
        self._shape = self._existing.get(CONF_SHAPE, LINEAR)
        return await self.async_step_shape()

    def _finish(self, options: dict[str, Any]) -> ConfigFlowResult:
        return self.async_create_entry(data=options)
