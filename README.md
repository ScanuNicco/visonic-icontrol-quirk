# Proof of Concept ZHA Driver for Visonic Motion Sensors

A Home Assistant [ZHA](https://www.home-assistant.io/integrations/zha/) custom quirk for Visonic "SMA" Zigbee motion sensors. These were sold for Comcast Xfinity Home and other iControl-based systems.

These sensors join any Zigbee network, but on their own they show up as an unknown device. They send nothing useful and drop off after a few seconds. They use iControl's proprietary protocol, which hides everything inside manufacturer-specific IAS Zone frames, and they wait for the hub to complete a pairing exchange. This quirk completes that exchange and translates the frames into normal entities:

- Motion
- Tamper
- Battery low
- Trouble (diagnostic)
- Battery voltage and percentage
- Temperature (measured inside the case, so approximate)

The protocol details come from Comcast's open-source [zilker-sdk](https://github.com/rdkcentral/zilker-sdk) (Apache-2.0).

**This is a proof of concept.** It works for me, but expect rough edges.

## Supported models

**Tested:** Visonic Next Plus K9-85 SMA (reports itself as "NEXT K85 SMA", firmware 4.0.11).

**Untested, but likely to work:** these are the other motion sensors in iControl's device list, so they should use the same messages.

- NEXTPlus-K9-85 SMA (a second device type ID for the K9-85)
- CLIP SMA
- Discovery PIR SMA
- Discovery K9-80 SMA
- Discovery Quad 80 SMA
- Tower 40 MCW SMA
- K9-40 MCW SMA

Visonic's door/window, smoke, water and other SMA sensors use the same protocol but are not handled yet. They're ignored, so the quirk won't interfere with them.

Tested with Home Assistant 2026.12 (zha 2.5.2, zha-quirks 2.5.1) and a Silicon Labs EZSP coordinator.

## Install

1. Copy `custom_quirks/visonic_icontrol.py` to `/config/custom_quirks/` on your Home Assistant install.
2. Add this to `configuration.yaml`:
   ```yaml
   zha:
     custom_quirks_path: /config/custom_quirks/
   ```
3. Restart Home Assistant.
4. If the sensor was already joined, remove it from ZHA. Then open ZHA's "Add device" screen and power-cycle the sensor so it rejoins. The pairing exchange takes a few seconds, and the sensor should then appear as "Visonic Next Plus K9-85 SMA".

## Notes

- The indicator LED can't be controlled from Home Assistant. Use the On/Off jumper inside the sensor.
- After a motion report, the sensor normally ignores motion until it has seen none for about 2 minutes. This saves battery and is Visonic's design, not a bug. For about 15 minutes after power-up, it runs in walk-test mode and reports every detection.
- To see what the quirk is doing, use ZHA's "Enable debug logging" button, or set `zhaquirks.visonic_icontrol: debug` under `logger:`.

## Tests

```
pip install zha zha-quirks pytest pytest-asyncio
pytest -o asyncio_mode=auto tests
```

## License

Apache-2.0
