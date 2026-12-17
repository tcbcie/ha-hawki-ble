"""v0.5: usage & days to empty, delivery detection, status, low oil, restart persistence."""
import asyncio, importlib, pathlib, random, sys, tempfile, time, types
from unittest.mock import MagicMock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from homeassistant.core import HomeAssistant  # noqa: E402

hist = importlib.import_module("custom_components.hawki_ble.history")
tankm = importlib.import_module("custom_components.hawki_ble.tank")
dec = importlib.import_module("custom_components.hawki_ble.decode")
binary = importlib.import_module("custom_components.hawki_ble.binary_sensor")
sensor = importlib.import_module("custom_components.hawki_ble.sensor")
coord = importlib.import_module("custom_components.hawki_ble.coordinator")
runtime = importlib.import_module("custom_components.hawki_ble.runtime")
event = importlib.import_module("custom_components.hawki_ble.event")
importlib.import_module("custom_components.hawki_ble.diagnostics")

BOX = tankm.Tank(shape="rectangular", length=1000, width=1000, height=1000)  # 1 mm of oil = 1 L, 1000 L
T0 = 1_797_000_000.0


def simulate(days=4.0, per_day=10.0, start_mm=300.0, noise=3, seed=1):
    """Hourly readings, oil falling per_day L/day, radar noise +-noise mm."""
    rnd = random.Random(seed)
    h = hist.History()
    refills = []
    for i in range(int(days * 24)):
        d = int(round(start_mm + per_day * i / 24 + rnd.uniform(-noise, noise)))
        if (r := h.add(T0 + i * 3600, d, BOX)) is not None:
            refills.append(r)
    return h, refills, d


def test_usage_and_days_to_empty_despite_noise():
    h, refills, d = simulate()
    s = h.stats(BOX, T0 + 4 * 86400, d)
    assert refills == []                       # radar noise is not a delivery
    assert s.unit == "L" and abs(s.usage_per_day - 10) < 1.5
    remaining = 1000 - d
    assert abs(s.days_to_empty - remaining / s.usage_per_day) <= 1


def test_not_enough_history_yet():
    h, _, d = simulate(days=1.5)
    s = h.stats(BOX, T0 + 1.5 * 86400, d)
    assert s.usage_per_day is None and s.days_to_empty is None and s.unit == "L"


def test_delivery_detected_once_and_usage_ignores_it():
    h, _, d = simulate(days=3, start_mm=800)   # ~170 L left, room for a 600 L delivery
    t = T0 + 3 * 86400
    first = h.add(t, d - 600, BOX)            # one high reading alone isn't enough (could be a glitch)
    second = h.add(t + 3600, d - 601, BOX)    # confirmed by the next reading
    third = h.add(t + 7200, d - 600, BOX)
    assert first is None and second is not None and third is None
    assert second.unit == "L" and 590 <= second.added <= 610
    for i in range(3, 30):                    # keep using 10 L/day after the delivery
        h.add(t + i * 3600, int(d - 600 + 10 * i / 24), BOX)
    s = h.stats(BOX, t + 30 * 3600, int(d - 600 + 10 * 30 / 24))
    assert abs(s.usage_per_day - 10) < 2       # the +600 L jump didn't count as negative usage


def test_history_survives_shape_change():
    h, _, d = simulate()
    linear = tankm.Tank(shape="linear", height=1000)  # % only, no capacity
    s = h.stats(linear, T0 + 4 * 86400, d)
    assert s.unit == "%" and abs(s.usage_per_day - 1.0) < 0.2  # 10 mm/day of 1000 mm = 1 %/day


def test_status():
    mk = lambda **kw: dec.HawkiReading(**{**dict(packet_type=3, distance_mm=500, nearly_empty=False, no_target=False,
        sensor_clock=1_797_000_000, battery_pct=90, battery_v=3.08, temperature_c=10, float_sensor=0,
        error_status=0, firmware=19, payload=b""), **kw})
    assert dec.status_of(mk()) == "ok"
    assert dec.status_of(mk(distance_mm=None, no_target=True)) == "no_target"
    assert dec.status_of(mk(distance_mm=None, no_target=True, sensor_clock=949_000_000)) == "waiting"
    assert dec.status_of(mk(distance_mm=None, nearly_empty=True)) == "nearly_empty"
    assert dec.status_of(mk(error_status=4)) == "error"
    # our monitor before activation: placeholders with the clock in 2000
    assert dec.status_of(dec.decode(bytes.fromhex("c34b3789f3fff3100313"))) == "waiting"


def test_low_oil_threshold():
    assert binary.low_oil(24.9, 25) is True and binary.low_oil(25, 25) is True and binary.low_oil(30, 25) is False
    assert binary.low_oil(None, 25) is None
    r = dec.decode(bytes.fromhex("032b8716a90bf0080313"))  # 186 mm
    u = coord.HawkiUpdate(reading=r, rssi=-50, received=None)
    opts = {"shape": "rectangular", "length_mm": 1000, "width_mm": 1000, "height_mm": 1000, "low_level_pct": 25}
    vals = {k.key: v for k, v in binary._to_update(u, "x", opts).entity_data.items()}
    assert vals["low_oil"] is False            # 81 % full
    vals = {k.key: v for k, v in binary._to_update(u, "x", {**opts, "low_level_pct": 90}).entity_data.items()}
    assert vals["low_oil"] is True
    assert "low_oil" not in {k.key for k in binary._to_update(u, "x", {}).entity_data}  # no tank: no entity


def test_sensor_mapping_v05():
    r = dec.decode(bytes.fromhex("032b8716a90bf0080313"))
    u = coord.HawkiUpdate(reading=r, rssi=-50, received=None, stats=hist.Stats(12.5, "L", 65, 5))
    ent = types.SimpleNamespace(options={"shape": "rectangular", "length_mm": 1000, "width_mm": 1000, "height_mm": 1000})
    upd = sensor.to_data_update(ent, "x", u)
    v = {k.key: val for k, val in upd.entity_data.items()}
    assert v["status"] == "ok" and v["usage"] == 12.5 and v["days_to_empty"] == 65 and v["volume"] == 814.0
    descs = {k.key: d for k, d in upd.entity_descriptions.items()}
    assert descs["distance"].entity_category == "diagnostic"       # tank set: raw distance tucked away
    v0 = sensor.to_data_update(types.SimpleNamespace(options={}), "x", u)
    assert {k.key: d for k, d in v0.entity_descriptions.items()}["distance"].entity_category is None
    assert "usage" not in {k.key for k in v0.entity_data}


def info(payload_hex):
    from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
    p = bytes.fromhex(payload_hex)
    raw = bytes.fromhex("110733e1dcda6f883335ddff2213231900000bff") + p
    return BluetoothServiceInfoBleak(
        name="x", address="C0:FF:EE:00:12:34", rssi=-50, manufacturer_data={int.from_bytes(p[:2], "little"): p[2:]},
        service_data={}, service_uuids=[], source="proxy", device=MagicMock(), advertisement=MagicMock(),
        connectable=False, time=time.monotonic(), tx_power=None, raw=raw)


def test_last_reading_and_history_survive_restart_and_refill_event_fires():
    async def main():
        with tempfile.TemporaryDirectory() as d:
            hass = HomeAssistant(d)
            entry = types.SimpleNamespace(entry_id="e1", unique_id="C0:FF:EE:00:12:34", title="HAWKi 1234",
                                          options={"shape": "rectangular", "length_mm": 1000, "width_mm": 1000,
                                                   "height_mm": 1000}, data={})
            rt = await runtime.HawkiRuntime.async_create(hass, entry)
            u1 = rt.handle(info("032b8716a90bf0080313"))
            assert u1.is_new and len(rt.history.samples) == 1
            again = rt.handle(info("032b8716a90bf0080313"))  # the same reading repeated
            assert not again.is_new and len(rt.history.samples) == 1
            await rt.async_flush()

            rt2 = await runtime.HawkiRuntime.async_create(hass, entry)  # "restart"
            u2 = rt2.handle(info("032b8716a90bf0080313"))
            assert not u2.is_new and u2.received == u1.received      # Last reading keeps its real time
            assert len(rt2.history.samples) == 1

            # Delivery: event entity receives it through the dispatcher.
            ev = event.DeliveryEvent(entry)
            ev.hass, ev.entity_id = hass, "event.hawki_1234_delivery"
            ev.async_write_ha_state = MagicMock()
            from homeassistant.helpers.dispatcher import async_dispatcher_connect
            async_dispatcher_connect(hass, runtime.refill_signal(entry), ev._on_refill)
            rt2._announce(hist.Refill(ts=1.0, before=120.0, after=900.0, unit="L"))
            await hass.async_block_till_done()
            assert ev.state_attributes["event_type"] == "refill" and ev.state_attributes["added"] == 780.0
            await hass.async_stop(force=True)
    asyncio.run(main())


def test_fix_categories():
    from homeassistant.const import EntityCategory
    from homeassistant.helpers import entity_registry as er
    for name in ("async_get_entity_id", "async_get", "async_remove"):
        assert hasattr(er.EntityRegistry, name)  # the registry API we rely on exists in this HA version

    addr = "C0:FF:EE:00:12:34"

    class FakeRegistry:
        def __init__(self, cats):
            self.entries = {f"sensor.hawki_1234_{k}": types.SimpleNamespace(entity_category=c, uid=f"{addr}-{k}")
                            for k, c in cats.items()}
        def async_get_entity_id(self, domain, platform, uid):
            return next((e for e, v in self.entries.items() if v.uid == uid), None)
        def async_get(self, entity_id):
            return self.entries.get(entity_id)
        def async_remove(self, entity_id):
            del self.entries[entity_id]

    import unittest.mock as um
    reg = FakeRegistry({"temperature": None, "distance": None})
    entry = types.SimpleNamespace(unique_id=addr, options={})
    with um.patch.object(sensor.er, "async_get", return_value=reg):
        sensor._fix_categories(None, entry)
        assert "sensor.hawki_1234_temperature" not in reg.entries   # main -> diagnostic: recreated
        assert "sensor.hawki_1234_distance" in reg.entries          # no tank: distance stays visible
        entry.options = {"shape": "rectangular", "length_mm": 1, "width_mm": 1, "height_mm": 1}
        sensor._fix_categories(None, entry)
        assert "sensor.hawki_1234_distance" not in reg.entries      # tank set: moves to diagnostics
        reg2 = FakeRegistry({"temperature": EntityCategory.DIAGNOSTIC, "distance": EntityCategory.DIAGNOSTIC})
    with um.patch.object(sensor.er, "async_get", return_value=reg2):
        sensor._fix_categories(None, entry)
        assert len(reg2.entries) == 2                                # already right: left alone
