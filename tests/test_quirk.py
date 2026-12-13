"""Offline tests: real zigpy/zha/zhaquirks, simulated radio and sensor."""
import asyncio
import pathlib
from unittest.mock import AsyncMock, MagicMock

import pytest
import zhaquirks
import zigpy.device
import zigpy.types as t
import zigpy.zdo.types as zdo_t
from zha.quirks import DEVICE_REGISTRY
from zha.zigbee.device import Device

QUIRKS = str(pathlib.Path(__file__).parents[1] / "custom_quirks")
IEEE = t.EUI64.convert("00:0d:6f:00:11:22:33:44")

@pytest.fixture(scope="session", autouse=True)
def load(): zhaquirks.setup(QUIRKS)

def raw(manuf=0x10A0, dtype=0xFFFF, model=None, clusters=(0,)):
    app = MagicMock()
    app._req_listeners = __import__("collections").defaultdict(list)
    app.request = AsyncMock(return_value=(0, "ok"))
    app.config = {}
    app._dblistener = None
    app._packet_priority_var.get.return_value = 0
    d = zigpy.device.ZigbeeDevice(app, IEEE, t.NWK(0xBE97))
    d.node_desc = zdo_t.NodeDescriptor(2, 64, 128, manuf, 82, 82, 0, 82, 0)
    d.model = model
    ep = d.add_endpoint(1); ep.profile_id = 260; ep.device_type = dtype
    ep.status = zigpy.endpoint.Status.ZDO_INIT
    for c in clusters: ep.add_input_cluster(c)
    d.status = zigpy.device.Status.ENDPOINTS_INIT
    return d

def send(dev, cmd, payload, fc=0x05, mfg=0x10A0, tsn=[0]):
    tsn[0] += 1
    dev.packet_received(t.ZigbeePacket(
        tsn=77, profile_id=260, cluster_id=0x0500, src_ep=1, dst_ep=1, lqi=170, rssi=-57,
        src=t.AddrModeAddress(addr_mode=t.AddrMode.NWK, address=dev.nwk),
        data=t.SerializableBytes(bytes([fc]) + mfg.to_bytes(2, "little") + bytes([tsn[0], cmd]) + payload)))

INFO = bytes([1, 2, 3, 0x37, 0, 0] + [0] * 12)
def status(b1, mv=2940, temp=(21, 5)): return bytes([1, b1, 0]) + mv.to_bytes(2, "big") + bytes([200, 170, temp[0] & 0xFF, temp[1]])
def sent(dev): return [c.kwargs["data"] for c in dev._application.request.call_args_list]

@pytest.mark.parametrize("kw", [dict(manuf=0x1234), dict(dtype=0x0402), dict(model="MCT-340 E"), dict(clusters=(0, 0x500))])
def test_other_devices_untouched(kw):
    e = DEVICE_REGISTRY.match_entry(raw(**kw))
    assert e is None or e.source.module != "visonic_icontrol"

def test_reload_does_not_duplicate():
    zhaquirks.setup(QUIRKS)
    assert sum(e.source is not None and e.source.module == "visonic_icontrol" for e in DEVICE_REGISTRY) == 1

# cluster-specific, general-type (as in the hub's 0x14 frames), and server-to-client frames
@pytest.mark.parametrize("fc", [0x05, 0x04, 0x14, 0x0D, 0x1D, 0x0C])
@pytest.mark.parametrize("mfg", [0x10A0, 0x4256])
async def test_motion_battery_temp(fc, mfg):
    d = DEVICE_REGISTRY.resolve(raw()); ep = d.endpoints[1]
    send(d, 4, status(0x01), fc, mfg)
    assert ep.ias_zone.get("zone_status") == 1
    assert ep.power.get("battery_voltage") == 29
    assert ep.power.get("battery_percentage_remaining") == 180
    assert ep.temperature.get("measured_value") == 2150
    send(d, 4, status(0x30, temp=(-5, 5)), fc, mfg)
    z = ep.ias_zone.get("zone_status")
    assert not z & 1 and z & 4 and z & 8
    assert ep.temperature.get("measured_value") == -550

CONFIG = bytes([0,0,0,0, 0x8C,0x0A, 1, 0x90, 0x08,0x07, 1,0, 0])

async def test_info_runs_hub_pairing():
    d = DEVICE_REGISTRY.resolve(raw())
    send(d, 3, INFO, fc=0x14); await asyncio.sleep(0.05)
    f = sent(d)
    assert [x[4] for x in f] == [0x25, 0x23, 0x24, 0x22] and all(x[:3] == b"\x15\xa0\x10" for x in f)
    assert f[1][5:] == CONFIG

async def test_announce_is_answered():
    d = DEVICE_REGISTRY.resolve(raw())
    send(d, 1, b"", fc=0x14); await asyncio.sleep(1)
    assert [(x[0], x[4]) for x in sent(d)] == [(0x14, 2)]

async def test_frames_captured_from_the_real_sensor():
    """Payloads recorded 12/12/2026; status messages come from endpoint 2."""
    d = DEVICE_REGISTRY.resolve(raw()); ep = d.endpoints[1]
    def rx(src_ep, hexdata):
        d.packet_received(t.ZigbeePacket(profile_id=260, cluster_id=0x0500, src_ep=src_ep, dst_ep=1, tsn=1, lqi=228, rssi=-43,
            src=t.AddrModeAddress(addr_mode=t.AddrMode.NWK, address=d.nwk), data=t.SerializableBytes(bytes.fromhex(hexdata))))
    rx(1, "14a010010304000b22000000150 01d8c0a0012080701000000000004".replace(" ", ""))
    await asyncio.sleep(0.05); assert len(sent(d)) == 4
    rx(1, "14a0100208015543524630303030303030303031353400")
    for data, motion, volts in (("14a010030401 01000bb8deff15050000000000", 1, 30), ("14a010040401 00000ab7deff15050000000000", 0, 27),
                                ("14a010050401 01000ab9deff15050000000000", 1, 27), ("14a010060401 00000ab8deff15050000000000", 0, 27)):
        rx(2, data.replace(" ", ""))
        assert ep.ias_zone.get("zone_status") == motion
        assert ep.power.get("battery_voltage") == volts
        assert ep.temperature.get("measured_value") == 2150

async def test_bad_frames_are_harmless():
    d = DEVICE_REGISTRY.resolve(raw())
    for cmd in (1, 3, 4, 5, 0x0F, 0x40): send(d, cmd, b"")
    send(d, 3, bytes([1, 2, 3, 0x20, 0, 0])); await asyncio.sleep(0.05)
    assert d.endpoints[1].ias_zone.get("zone_status") == 0

async def test_zha_entities():
    d = DEVICE_REGISTRY.resolve(raw())
    gw = MagicMock(); gw.state.node_info.ieee = t.EUI64.convert("00:00:00:00:00:00:00:01")
    z = Device.new(d, gw)
    await z.async_configure(); await z.async_initialize(); await asyncio.sleep(0.05)
    ents = {type(e).__name__: e for e in z.platform_entities.values()}
    print(z.manufacturer, z.model, sorted(ents))
    zone = ents["IASZone"]
    assert str(zone.device_class) == "motion" or zone.device_class.value == "motion"
    assert "Battery" in ents and "Temperature" in ents
    send(d, 4, status(1)); assert zone.is_on is True
    send(d, 4, status(0)); assert zone.is_on is False

async def test_one_failed_message_does_not_stop_pairing():
    d = DEVICE_REGISTRY.resolve(raw())
    d._application.request.side_effect = [RuntimeError("no ack"), None, None, None]
    send(d, 3, INFO); await asyncio.sleep(0.05)
    assert [x[4] for x in sent(d)] == [0x25, 0x23, 0x24, 0x22]

async def test_tamper_battery_trouble_entities():
    d = DEVICE_REGISTRY.resolve(raw())
    gw = MagicMock(); gw.state.node_info.ieee = t.EUI64.convert("00:00:00:00:00:00:00:01")
    z = Device.new(d, gw)
    await z.async_configure(); await z.async_initialize()
    ents = {e.unique_id.rsplit("-", 1)[-1]: e for e in z.platform_entities.values() if type(e).__name__ != "IASZone"}
    motion = next(e for e in z.platform_entities.values() if type(e).__name__ == "IASZone")
    tamper, low, trouble = ents["tamper"], ents["battery_low"], ents["trouble"]
    assert (tamper.device_class, low.device_class, trouble.device_class) == ("tamper", "battery", "problem")
    for b1, expect in ((0x00, (0,0,0,0)), (0x10, (0,1,0,0)), (0x11, (1,1,0,0)), (0x20, (0,0,1,0)), (0x40, (0,0,0,1)), (0x00, (0,0,0,0))):
        send(d, 4, status(b1))
        assert (motion.is_on, tamper.is_on, low.is_on, trouble.is_on) == tuple(map(bool, expect)), hex(b1)
