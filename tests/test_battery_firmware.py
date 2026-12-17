"""Battery-low sensor and firmware-change repair, run against a real Home Assistant core + issue registry."""
import asyncio, importlib, pathlib, sys, tempfile, types
from unittest.mock import MagicMock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.helpers import issue_registry as ir  # noqa: E402

binary = importlib.import_module("custom_components.hawki_ble.binary_sensor")
fw = importlib.import_module("custom_components.hawki_ble.firmware")
repairs = importlib.import_module("custom_components.hawki_ble.repairs")
coord = importlib.import_module("custom_components.hawki_ble.coordinator")
const = importlib.import_module("custom_components.hawki_ble.const")
dec = importlib.import_module("custom_components.hawki_ble.decode")


def test_battery_low_threshold():
    assert binary.battery_low(3.16) is False      # ours today (97 %)
    assert binary.battery_low(2.98) is False      # 82 %, normal mid-life
    assert binary.battery_low(2.78) is True       # warn here
    assert binary.battery_low(2.74) is True       # Magnus "bad"
    assert binary.battery_low(None) is None


def test_battery_low_from_advert():
    r = dec.decode(bytes.fromhex("438FA4AFD62B00F00113"))  # Magnus-app vector: 62 % = 2.74 V
    upd = binary._to_update(coord.HawkiUpdate(reading=r, rssi=-60, received=None))
    assert {k.key: v for k, v in upd.entity_data.items()}["battery_low"] is True


def test_decide():
    assert fw.decide(None, 19) == "accept"
    assert fw.decide(None, 20) == "raise"
    assert fw.decide(19, 19) == "clear"
    assert fw.decide(19, 21) == "raise"
    assert fw.decide(19, None) == "none"


def test_watcher_and_repair_flow_with_real_issue_registry():
    async def main():
        with tempfile.TemporaryDirectory() as d:
            hass = HomeAssistant(d)
            await ir.async_load(hass)
            entry = types.SimpleNamespace(entry_id="e1", title="HAWKi 1234", data={})

            def update_entry(e, data):
                e.data = data
            hass.config_entries = MagicMock()
            hass.config_entries.async_update_entry.side_effect = update_entry
            hass.config_entries.async_get_entry.return_value = entry
            reg = ir.async_get(hass)
            w = fw.FirmwareWatcher(hass, entry)

            w.check(19)  # first sight, tested -> recorded silently
            assert entry.data == {const.DATA_FIRMWARE: 19} and not reg.issues
            w.check(19)
            assert not reg.issues

            w.check(21)  # update via the Magnus app
            issue = reg.async_get_issue(const.DOMAIN, "firmware_changed_e1")
            assert issue and issue.is_fixable and issue.translation_placeholders["new"] == "21"
            assert issue.translation_placeholders["old"] == "19"

            flow = await repairs.async_create_fix_flow(hass, issue.issue_id, issue.data)
            flow.hass, flow.handler, flow.flow_id = hass, const.DOMAIN, "f"
            r = await flow.async_step_init()
            assert r["type"] == "form" and r["description_placeholders"] == {"new": "21", "tested": "19"}
            r = await flow.async_step_confirm({})
            assert r["type"] == "create_entry" and entry.data[const.DATA_FIRMWARE] == 21

            ir.async_delete_issue(hass, const.DOMAIN, issue.issue_id)  # what the repairs manager does next
            w2 = fw.FirmwareWatcher(hass, entry)  # after a restart
            w2.check(21)
            assert not reg.issues
            await hass.async_stop(force=True)
    asyncio.run(main())
