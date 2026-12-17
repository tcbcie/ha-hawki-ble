"""Checks the integration against the real Home Assistant 2026.12 APIs (no running instance)."""
import importlib, sys, pathlib, time, types
from unittest.mock import MagicMock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak  # noqa: E402

pkg = importlib.import_module("custom_components.hawki_ble")
coord = importlib.import_module("custom_components.hawki_ble.coordinator")
sensor = importlib.import_module("custom_components.hawki_ble.sensor")
binary = importlib.import_module("custom_components.hawki_ble.binary_sensor")
flow = importlib.import_module("custom_components.hawki_ble.config_flow")
const = importlib.import_module("custom_components.hawki_ble.const")

ADDR = "C0:FF:EE:00:12:34"
RAW_NO_TARGET = "110733e1dcda6f883335ddff2213231900000bffc34b3789f3fff3100313"
RAW_186 = "110733e1dcda6f883335ddff2213231900000bff032b8716a90bf0080313"


def info(raw_hex, with_raw=True, merged=None):
    raw = bytes.fromhex(raw_hex)
    p = raw[-10:]
    mfr = merged if merged is not None else {int.from_bytes(p[:2], "little"): p[2:]}
    kw = dict(name=ADDR, address=ADDR, rssi=-46, manufacturer_data=mfr, service_data={},
              service_uuids=[const.SERVICE_UUID], source="F0:24:F9:BA:E6:DA", device=MagicMock(),
              advertisement=MagicMock(), connectable=False, time=time.monotonic(), tx_power=None)
    try:
        return BluetoothServiceInfoBleak(**kw, raw=raw if with_raw else None)
    except TypeError:
        return BluetoothServiceInfoBleak(**kw)


def test_flow_detects_hawki():
    assert flow._is_hawki(info(RAW_186)) and flow._title(info(RAW_186)) == "HAWKi 1234"


def test_parser_raw_and_merged():
    p = coord.HawkiParser()
    a = p.update(info(RAW_NO_TARGET))
    assert a.reading.no_target and a.rssi == -46
    b = p.update(info(RAW_186))
    assert b.reading.distance_mm == 186 and b.received >= a.received
    # No raw: HA's merged manufacturer_data holds both payloads; the new key must win.
    q = coord.HawkiParser()
    p1, p2 = bytes.fromhex(RAW_NO_TARGET)[-10:], bytes.fromhex(RAW_186)[-10:]
    k1, k2 = int.from_bytes(p1[:2], "little"), int.from_bytes(p2[:2], "little")
    assert q.update(info(RAW_NO_TARGET, with_raw=False, merged={k1: p1[2:]})).reading.no_target
    r = q.update(info(RAW_186, with_raw=False, merged={k1: p1[2:], k2: p2[2:]}))
    assert r.reading.distance_mm == 186
    same = q.update(info(RAW_186, with_raw=False, merged={k1: p1[2:], k2: p2[2:]}))
    assert same.reading.distance_mm == 186 and same.received == r.received


def entry(options):
    return types.SimpleNamespace(options=options, title="HAWKi 1234")


def values(upd):
    return {k.key: v for k, v in upd.entity_data.items()}


def test_sensor_mapping():
    u = coord.HawkiParser().update(info(RAW_186))
    v = values(sensor.to_data_update(entry({}), "HAWKi 1234", u))
    assert v["distance"] == 186 and v["battery"] == 97 and v["temperature"] == 15 and "level" not in v
    v = values(sensor.to_data_update(entry({const.CONF_DEPTH: 1040, const.CONF_OFFSET: 0, const.CONF_CAPACITY: 1200}), "x", u))
    assert v["level"] == 82.1 and v["volume"] == 985.4
    d = sensor.to_data_update(entry({}), "HAWKi 1234", u).devices[None]
    assert d["sw_version"] == "19" and d["model"] == "HAWKi"
    rect = {const.CONF_SHAPE: "rectangular", const.CONF_LENGTH: 1500, const.CONF_WIDTH: 1000,
            const.CONF_HEIGHT: 1000, const.CONF_OUTLET: 50, const.CONF_OFFSET: 0}
    v = values(sensor.to_data_update(entry(rect), "x", u))  # 186 mm gap -> 814 mm oil
    assert v["oil_depth"] == 814 and v["volume"] == 1146.0 and v["capacity"] == 1425.0 and v["level"] == 80.4


def test_binary_mapping():
    p = coord.HawkiParser()
    assert values(binary._to_update(p.update(info(RAW_NO_TARGET)))) == {"problem": True, "nearly_empty": False, "battery_low": False}
    assert values(binary._to_update(p.update(info(RAW_186)))) == {"problem": False, "nearly_empty": False, "battery_low": False}
