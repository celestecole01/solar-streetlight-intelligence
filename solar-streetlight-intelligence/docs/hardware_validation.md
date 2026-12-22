# Hardware validation protocol

**Status: NOT RUN.** No ESP32 has been built or tested by the author. Fill the "Result" column only from real
measurements; keep raw evidence (photos, serial logs, multimeter readings). Virtual Twin results never count here.

| # | Test | Procedure | Pass criterion | Result |
|---|---|---|---|---|
| 1 | Boot and identity | Flash, open serial monitor | Prints boot id, both INA219 `ok`, config version | NOT RUN |
| 2 | Solar voltage/current | Compare INA219 #1 with a multimeter at 3 light levels | Within the tolerance you set before testing (record it) | NOT RUN |
| 3 | Battery voltage | Compare `battery_v` with a multimeter | Within tolerance | NOT RUN |
| 4 | LED output and PWM | Command 25/50/100 % via Pole Explorer shadow | Visible brightness steps; current rises with PWM | NOT RUN |
| 5 | Night hysteresis | Cover and uncover the LDR repeatedly | No flicker; changes only after the debounce | NOT RUN |
| 6 | Charge/discharge observation | Log battery voltage over a charge and a load period | Trend direction matches physical situation (not an SoC claim) | NOT RUN |
| 7 | Sensor failure | Disconnect INA219 #2 while LED is on | Serial shows fault; LED capped at 30 %; telemetry continues with null battery | NOT RUN |
| 8 | Communication failure | Turn the Wi-Fi AP off for 10 minutes | Readings buffer (`buffered` count rises); LED keeps working | NOT RUN |
| 9 | Reconnection and replay | Turn Wi-Fi on | Buffered readings arrive in order; none lost; no duplicates stored | NOT RUN |
| 10 | Batch idempotency | Power-cycle during a send | After reboot a new boot id is used; old readings are not duplicated | NOT RUN |
| 11 | Shadow acknowledgement | Apply interval 30 s in the UI | Device applies it, reports version, UI shows "in sync" | NOT RUN |
| 12 | Safety precedence | Push `low_battery_cutoff_v` = 9 and `led_max_pwm_pct` = 40 | Cutoff rejected (stays in delta); PWM never exceeds 40 | NOT RUN |
| 13 | Request signing | Set `SSI_REQUIRE_SIGNATURE=true` | Device still ingests; an unsigned curl is rejected with 401 | NOT RUN |
| 14 | Firmware identification | Upload `.pio/build/esp32dev/firmware.elf` in Firmware Lab | SHA-256 and architecture shown (Xtensa) | NOT RUN |

Software-only prerequisite you can run now: `python scripts/device_emulator.py --uid <uid> --key <key> --scenario outage-replay`
(this posts as `live_esp32`; use a scratch database).
