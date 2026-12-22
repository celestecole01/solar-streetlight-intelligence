# Implementation matrix

Legend. **Ran**: executed in the authoring sandbox. **Written**: exists, not executable there. **HW**: validated on real hardware (none).

| Feature | Implemented | Tested | HW |
|---|---|---|---|
| Python pure logic: energy, quality, simulator, optimizer, peers, DSL, diagnostics, ML, KPIs, firmware analysis, backup, PDF | Yes | Ran (156 incl. DSL fuzz, firmware cross-checks and weather client) | No |
| Backend DB/API layer (ingestion, shadow, SSE, rules, incidents, work orders, reports, fleet, optimizer) | Yes | Written | No |
| React frontend, eight workspaces | Yes | Written (not built) | No |
| Optional Open-Meteo sync: parser, classified errors, cache, TTL, offline fallback, energy indicator | Yes | Ran (19 parser/client tests with mocked HTTP); DB/API tests Written; **never called the live API** | No |
| Optional HMAC request signing, server side | Yes | Ran (policy and cross-language), endpoint Written | No |
| ESP32 portable core in C99: SHA-256/HMAC, ring buffer, clock/ISO time, config validation, hysteresis, safety decision, INA219 math, sensor health, batch JSON, backoff | Yes | Ran (855 checks with ASan/UBSan) | No |
| C core output accepted by the server schema; C signature equals backend signature | Yes | Ran | No |
| ESP32 Arduino layer: INA219 driver, LDR, MOSFET PWM, Wi-Fi/NTP, HTTP batch, shadow sync, NVS config, watchdog | Yes | **Not compiled** | No |
| PlatformIO build | n/a | Not run | No |
| Device emulator script | Yes | Not run | No |
| Wiring guide, BOM sheet, hardware test protocol | Yes (documents) | n/a | No |
| Any of the 14 hardware tests | n/a | n/a | **Not run** |
| COM-port / esptool inspector | No | n/a | n/a |
| Playwright e2e | No | n/a | n/a |
