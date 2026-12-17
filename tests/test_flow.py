"""Drives the config and options flows step by step (Home Assistant's FlowHandler, mocked hass)."""
import asyncio, importlib, pathlib, sys, types
from unittest.mock import MagicMock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
flow = importlib.import_module("custom_components.hawki_ble.config_flow")


def _new(cls, **attrs):
    f = cls()
    f.hass = MagicMock()
    f.handler = "hawki_ble"
    f.flow_id = "test"
    f.context = {"source": "bluetooth"}
    for k, v in attrs.items():
        setattr(f, k, v)
    return f


def run(coro):
    return asyncio.run(coro)


def test_setup_flow_shape_then_dimensions():
    f = _new(flow.HawkiConfigFlow, _title="HAWKi 1234")
    r = run(f.async_step_shape())
    assert r["type"] == "form" and r["step_id"] == "shape"
    r = run(f.async_step_shape({"shape": "horizontal_cylinder"}))
    assert r["step_id"] == "dimensions" and [str(k) for k in r["data_schema"].schema][:2] == ["diameter_mm", "length_mm"]
    r = run(f.async_step_dimensions({"diameter_mm": 1000, "length_mm": 2000, "outlet_mm": 1200, "offset_mm": 0}))
    assert r["type"] == "form" and r["errors"] == {"outlet_mm": "outlet_too_high"}
    r = run(f.async_step_dimensions({"diameter_mm": 1000, "length_mm": 2000, "outlet_mm": 50, "offset_mm": 0}))
    assert r["type"] == "form" and r["step_id"] == "review"
    # 1000 mm x 2 m horizontal cylinder = 1,571 L; 29 L sits below a 50 mm outlet.
    assert r["description_placeholders"]["summary"] == "Usable capacity: **1,541 L** (excluding 29 L below the outlet)"
    sugg = {str(k): k.description.get("suggested_value") for k in r["data_schema"].schema}
    assert sugg == {"low_level_pct": 25}
    r = run(f.async_step_review({"low_level_pct": 30}))
    assert r["type"] == "create_entry" and r["title"] == "HAWKi 1234"
    assert r["options"] == {"shape": "horizontal_cylinder", "diameter_mm": 1000, "length_mm": 2000, "outlet_mm": 50,
                            "offset_mm": 0, "low_level_pct": 30}


def test_review_text_without_dimensions():
    f = _new(flow.HawkiConfigFlow, _title="HAWKi 1234")
    run(f.async_step_shape({"shape": "linear"}))
    r = run(f.async_step_dimensions({"offset_mm": 0}))
    assert r["step_id"] == "review" and "only the distance" in r["description_placeholders"]["summary"]


def test_options_flow_prefills_and_changes_shape():
    entry = types.SimpleNamespace(options={"shape": "rectangular", "length_mm": 1500, "width_mm": 1000,
                                            "height_mm": 1000, "outlet_mm": 50, "offset_mm": 0, "low_level_pct": 30})
    o = flow.HawkiOptionsFlow()
    o.hass, o.handler, o.flow_id = MagicMock(), "x", "o"
    type(o).config_entry = property(lambda self: entry)
    r = run(o.async_step_init())
    assert r["step_id"] == "shape"
    r = run(o.async_step_shape({"shape": "rectangular"}))
    sugg = {str(k): k.description.get("suggested_value") for k in r["data_schema"].schema}
    assert sugg["length_mm"] == 1500 and sugg["height_mm"] == 1000
    r = run(o.async_step_shape({"shape": "vertical_cylinder"}))  # switching shape: no stale prefill
    assert all((k.description or {}).get("suggested_value") is None for k in r["data_schema"].schema)
    r = run(o.async_step_dimensions({"diameter_mm": 1200, "height_mm": 1500, "outlet_mm": 0, "offset_mm": 10}))
    assert r["step_id"] == "review" and "1,696 L" in r["description_placeholders"]["summary"]
    sugg = {str(k): k.description.get("suggested_value") for k in r["data_schema"].schema}
    assert sugg == {"low_level_pct": 30}  # keeps the threshold already set
    r = run(o.async_step_review({"low_level_pct": 30}))
    assert r["type"] == "create_entry" and r["data"]["shape"] == "vertical_cylinder" and r["data"]["low_level_pct"] == 30
