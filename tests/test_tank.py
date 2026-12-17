"""Tank geometry and config-flow form checks."""
import importlib, math, pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
tank = importlib.import_module("custom_components.hawki_ble.tank")
opts = importlib.import_module("custom_components.hawki_ble.options")
flow = importlib.import_module("custom_components.hawki_ble.config_flow")
const = importlib.import_module("custom_components.hawki_ble.const")
T = tank.Tank


def test_rectangular_with_outlet_and_offset():
    t = T(shape=tank.RECTANGULAR, length=1000, width=500, height=1000, outlet=100, offset=20)
    assert t.usable_capacity() == 450.0
    r = t.evaluate(470)  # 470 - 20 offset = 450 mm air gap -> 550 mm oil
    assert (r.depth_mm, r.remaining_l, r.level_pct) == (550, 225.0, 50.0)  # 275 L minus 50 L below the outlet
    assert t.evaluate(20).level_pct == 100.0 and t.evaluate(2000).remaining_l == 0.0


def test_vertical_cylinder():
    t = T(shape=tank.VERTICAL_CYLINDER, diameter=1000, height=1000)
    assert t.usable_capacity() == round(math.pi * 0.25 * 1000, 1)  # 785.4 L
    assert t.evaluate(500).level_pct == 50.0


def test_horizontal_cylinder_is_not_linear():
    t = T(shape=tank.HORIZONTAL_CYLINDER, diameter=1000, length=2000)
    assert t.usable_capacity() == 1570.8
    assert t.evaluate(500).remaining_l == 785.4  # half full by depth = half the volume
    quarter = t.evaluate(750)  # 250 mm of oil
    assert quarter.remaining_l == 307.1 and quarter.level_pct == 19.6  # not 25 %


def test_nearly_empty_and_unknown():
    t = T(shape=tank.RECTANGULAR, length=1000, width=1000, height=1000, outlet=50)
    assert t.evaluate(None, nearly_empty=True).level_pct == 0.0
    r = t.evaluate(None)
    assert r.level_pct is None and r.capacity_l == 950.0


def test_linear_matches_v010():
    t = opts.tank_from_options({const.CONF_DEPTH: 1040, const.CONF_CAPACITY: 1200})
    r = t.evaluate(95)
    assert (r.level_pct, r.remaining_l) == (90.9, 1090.4)
    assert not opts.tank_from_options({}).is_complete()


def test_incomplete_shape_gives_nothing():
    t = opts.tank_from_options({const.CONF_SHAPE: tank.RECTANGULAR, const.CONF_LENGTH: 1000})
    assert not t.is_complete() and t.evaluate(100).level_pct is None


def test_form_fields_and_validation():
    keys = lambda s: [str(k) for k in flow.dims_schema(s).schema]
    assert keys(tank.RECTANGULAR) == ["length_mm", "width_mm", "height_mm", "outlet_mm", "offset_mm"]
    assert keys(tank.HORIZONTAL_CYLINDER) == ["diameter_mm", "length_mm", "outlet_mm", "offset_mm"]
    assert keys(tank.LINEAR) == ["usable_depth_mm", "capacity_l", "offset_mm"]
    ok = {"diameter_mm": 1000, "length_mm": 2000, "outlet_mm": 50, "offset_mm": 0}
    assert flow.validate_dims(tank.HORIZONTAL_CYLINDER, ok) == {}
    assert flow.validate_dims(tank.HORIZONTAL_CYLINDER, {**ok, "outlet_mm": 1000}) == {"outlet_mm": "outlet_too_high"}
    # The form's schema accepts what the user types (selectors coerce numbers).
    assert flow.dims_schema(tank.VERTICAL_CYLINDER)({"diameter_mm": 900, "height_mm": 1200})["outlet_mm"] == 0
