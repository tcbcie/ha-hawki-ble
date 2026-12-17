"""Decoder tests: vectors confirmed against the Magnus app (hawki-pico) + our own monitor."""
import importlib.util, pathlib, sys

spec = importlib.util.spec_from_file_location(
    "hawki_decode", pathlib.Path(__file__).resolve().parents[1] / "custom_components/hawki_ble/decode.py")
dec = importlib.util.module_from_spec(spec); sys.modules["hawki_decode"] = dec; spec.loader.exec_module(dec)


def test_magnus_app_vector():
    r = dec.decode(bytes.fromhex("438FA4AFD62B00F00113"))
    assert (r.distance_mm, r.battery_pct, r.firmware, r.sensor_clock) == (701, 62, 19, 1794787572)
    assert r.battery_v == 2.74


def test_signed_temperature():
    assert dec.decode(bytes.fromhex("438FA4AFD62BE0F70113")).temperature_c == -2
    assert dec.decode(bytes.fromhex("438FA4AFD62BF0F30113")).temperature_c == 63


def test_our_monitor_no_target_then_reading():
    a = dec.decode(bytes.fromhex("c34b3789f3fff3100313"))
    assert a.no_target and a.distance_mm is None and a.battery_pct == 98 and a.temperature_c == 15
    b = dec.decode(bytes.fromhex("032b8716a90bf0080313"))
    assert b.distance_mm == 186 and not b.no_target and b.battery_pct == 97 and b.firmware == 19


def test_raw_extraction():
    raw = bytes.fromhex("110733e1dcda6f883335ddff2213231900000bffc34b3789f3fff3100313")
    assert dec.mfr_from_raw(raw).hex() == "c34b3789f3fff3100313"


def test_level():
    assert dec.level_pct(95, 1040, 0) == 90.9
    assert dec.level_pct(1200, 1040) == 0.0
    assert dec.level_pct(None, 1040) is None and dec.level_pct(95, None) is None


def test_rejects_garbage():
    assert dec.decode(b"\x01\x02") is None
    assert dec.decode(bytes.fromhex("6909d8bfc5461a58030c")) is None  # neighbour device seen by the proxy
