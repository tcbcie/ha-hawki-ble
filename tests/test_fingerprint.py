"""Firmware fingerprint: SMP/CBOR decoding (checked against cbor2), a fake BLE client, and the stored baseline/repair."""
import asyncio, hashlib, importlib, pathlib, struct, sys, tempfile, types
from unittest.mock import MagicMock

import cbor2

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.helpers import issue_registry as ir  # noqa: E402

smp = importlib.import_module("custom_components.hawki_ble.smp")
fpmod = importlib.import_module("custom_components.hawki_ble.fingerprint")
repairs = importlib.import_module("custom_components.hawki_ble.repairs")
const = importlib.import_module("custom_components.hawki_ble.const")
importlib.import_module("custom_components.hawki_ble.button")  # platform imports cleanly

H1 = hashlib.sha256(b"hawki fw 1.0.6").digest()
H2 = hashlib.sha256(b"hawki fw 1.0.7").digest()


def response(images, seq=0):
    body = cbor2.dumps({"images": images, "splitStatus": 0})
    return struct.pack(">BBHHBB", 1, 0, len(body), 1, seq, 0) + body


IMG = [{"slot": 0, "version": "1.0.6", "hash": H1, "bootable": True, "pending": False,
        "confirmed": True, "active": True, "permanent": False},
       {"slot": 1, "version": "1.0.5", "hash": H2, "bootable": True, "pending": False,
        "confirmed": False, "active": False, "permanent": False}]


def test_request_frame():
    assert smp.image_state_request(7) == bytes([0, 0, 0, 1, 0, 1, 7, 0, 0xA0])


def test_cbor_matches_cbor2():
    for v in [0, 23, 24, 255, 65535, 2**32, -1, -500, "", "1.0.6", b"\x00\xff", [1, [2, "x"]],
              {"a": {"b": [True, False, None]}}, {"images": IMG}]:
        assert smp.cbor_loads(cbor2.dumps(v)) == v, v
    # indefinite-length containers, which some encoders use
    assert smp.cbor_loads(bytes.fromhex("bf6161 9f0102ff ff")) == {"a": [1, 2]}


def test_parse_and_active_image():
    imgs = smp.parse_image_state(response(IMG))
    fp = smp.Fingerprint(images=imgs)
    assert fp.version == "1.0.6" and fp.hash == H1.hex() and len(fp.images) == 2


def test_error_response():
    body = cbor2.dumps({"rc": 8})
    frame = struct.pack(">BBHHBB", 1, 0, len(body), 1, 0, 0) + body
    try:
        smp.parse_image_state(frame)
    except ValueError as e:
        assert "rc=8" in str(e)
    else:
        raise AssertionError


class FakeClient:
    """Bleak-like: answers the SMP request in 20-byte notifications (small MTU)."""

    def __init__(self, frame):
        self.frame, self.cb, self.writes = frame, None, []
        self.chars = {smp.DIS_FIRMWARE: b"1.0.6", smp.HAWKI_FIRMWARE: b"0106"}

    async def read_gatt_char(self, uuid):
        return bytearray(self.chars[uuid])

    async def start_notify(self, uuid, cb):
        assert uuid == smp.SMP_CHAR
        self.cb = cb

    async def stop_notify(self, uuid):
        self.cb = None

    async def write_gatt_char(self, uuid, data, response=False):
        self.writes.append(bytes(data))
        for i in range(0, len(self.frame), 20):
            asyncio.get_running_loop().call_soon(self.cb, None, bytearray(self.frame[i:i + 20]))


def test_read_fingerprint_fragmented():
    c = FakeClient(response(IMG))
    fp = asyncio.run(smp.read_fingerprint(c))
    assert c.writes == [smp.image_state_request()]  # one read-only request, nothing else written
    assert fp.dis_firmware == "1.0.6" and fp.hawki_firmware == "0106" and fp.hash == H1.hex()


def test_baseline_then_change_raises_and_confirm_accepts():
    async def main():
        with tempfile.TemporaryDirectory() as d:
            hass = HomeAssistant(d)
            await ir.async_load(hass)
            entry = types.SimpleNamespace(entry_id="e1", title="HAWKi 1234", unique_id="C0:FF:EE:00:12:34", data={})
            hass.config_entries = MagicMock()
            hass.config_entries.async_update_entry.side_effect = lambda e, data: setattr(e, "data", data)
            hass.config_entries.async_get_entry.return_value = entry
            reg = ir.async_get(hass)
            reader = fpmod.FingerprintReader(hass, entry)

            reader.store({"version": "1.0.6", "hash": H1.hex(), "read_at": "t1"})
            assert entry.data[const.DATA_HASH] == H1.hex() and not reg.issues  # first read = baseline
            reader.store({"version": "1.0.6", "hash": H1.hex(), "read_at": "t2"})
            assert not reg.issues

            reader.store({"version": "1.0.6", "hash": H2.hex(), "read_at": "t3"})  # same version, new contents
            issue = reg.async_get_issue(const.DOMAIN, "fingerprint_changed_e1")
            assert issue and issue.translation_placeholders["new"] == H2.hex()[:12]
            assert entry.data[const.DATA_HASH] == H1.hex()  # not accepted until confirmed

            flow = await repairs.async_create_fix_flow(hass, issue.issue_id, issue.data)
            flow.hass, flow.handler, flow.flow_id = hass, const.DOMAIN, "f"
            assert (await flow.async_step_init())["description_placeholders"] == {
                "new": H2.hex()[:12], "old": H1.hex()[:12], "tested": "19"}
            assert (await flow.async_step_confirm({}))["type"] == "create_entry"
            assert entry.data[const.DATA_HASH] == H2.hex()
            await hass.async_stop(force=True)
    asyncio.run(main())


def test_watcher_triggers_reread_only_on_change():
    fw = importlib.import_module("custom_components.hawki_ble.firmware")
    calls = []
    entry = types.SimpleNamespace(entry_id="e", title="t", data={const.DATA_FIRMWARE: 19})
    w = fw.FirmwareWatcher(MagicMock(), entry, on_change=lambda: calls.append(1))
    w.check(19); w.check(19)
    assert calls == []          # startup / repeats: no connection
    w.check(20)
    assert calls == [1]         # version changed while running -> one re-read
