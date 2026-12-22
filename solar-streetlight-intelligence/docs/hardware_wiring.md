# Hardware wiring (prototype)

> **Status: design only. Nothing here has been built, powered or measured by the author.** Have a supervisor review the
> circuit before powering it. Keep voltages low, fuse the battery, and power the ESP32 from USB during validation.

## Parts (see `docs/bom.md` for the cost sheet)
ESP32 DevKit v1, two INA219 breakout boards, one LDR + 10 kOhm resistor, one logic-level N-MOSFET (for example IRLZ44N or
similar with Vgs(th) well below 3.3 V), 10 kOhm gate pull-down, 100-220 Ohm gate resistor, a small LED load suited to the
battery voltage with a series resistor or constant-current driver, a small solar panel with a charge controller that is
matched to the battery chemistry, a small battery, an inline fuse, breadboard and wires.

## Signal connections
| ESP32 pin | Connects to |
|---|---|
| GPIO21 (SDA), GPIO22 (SCL) | SDA/SCL of both INA219 boards (their own pull-ups are usually enough) |
| 3V3, GND | INA219 VCC/GND, LDR divider |
| GPIO34 | LDR divider midpoint (LDR to 3V3, 10 kOhm to GND) |
| GPIO25 | MOSFET gate through 100-220 Ohm; 10 kOhm gate-to-GND pull-down |

## Power path
```
Panel -> [INA219 #1 (0x40) shunt] -> charge controller -> battery (+ fuse)
Battery + -> [INA219 #2 (0x41) shunt] -> LED + -> LED - -> MOSFET drain ; MOSFET source -> GND
```
- INA219 #2 has its **A0 pad bridged** so it answers at 0x41.
- INA219 shunts sit on the high side. The bus-voltage register of #2 therefore reads roughly the battery voltage, which is
  what the firmware reports as `battery_v`. This is terminal voltage, not state of charge.
- All grounds common (ESP32, INA219s, MOSFET source, battery negative).
- Low-side MOSFET switching: LED current flows only when the gate is driven.

## Registering the device
1. Start the backend bound to your LAN address: `uvicorn app.main:app --host 0.0.0.0 --port 8000` (default is 127.0.0.1 only;
   only do this on a trusted network and consider setting `SSI_ADMIN_TOKEN`).
2. `POST /api/v1/devices` with the pole's real specs. Use `battery_chemistry` `lead_acid` or `lifepo4` (the only values the
   server accepts) with the correct nominal voltage. The key is returned once.
3. Copy `firmware/esp32/include/secrets.h.example` to `secrets.h` and fill in Wi-Fi, server URL, UID and key.
4. `cd firmware/esp32; pio run -t upload; pio device monitor`.

## Diagnostic thresholds
The seed rules assume a 12 V lead-acid pole (for example `battery_v < 11.2`). A smaller battery needs its own thresholds:
edit the rules in Rule Studio and dry-run them before relying on them.
