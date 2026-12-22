# Known limitations

- **Verification gaps:** the authoring environment could not install SQLAlchemy/FastAPI or the npm packages, and had no ESP32. Pure-logic Python, the C firmware core and the cross-language checks were executed; database/API tests, the frontend build and all hardware tests were not.
- **Firmware:** the Arduino layer (I2C driver, Wi-Fi, HTTP, NVS) has never been compiled or flashed. The portable core is tested on the host.
- **Buffering:** readings are buffered in RAM only (about 8 hours at 60 s); a power loss loses them. Flash persistence was not justified for this prototype.
- **Transport:** HTTP with optional HMAC signing; no TLS.
- **Time:** readings need NTP to be timestamped; before the first sync they are held (not sent) and timestamped retroactively once synced.
- **Battery:** only terminal voltage is measured; no state of charge or capacity is inferred. The optimizer uses an operator-entered charge assumption.
- **Diagnostics:** seed rule thresholds suit 12 V lead-acid poles; clear-sky yield is an estimate, not measured irradiance; peer comparison cannot prove a damaged panel.
- **ML:** experimental; validated only on synthetic data, which is not field accuracy.
- **Weather:** Open-Meteo data is model output on a horizontal plane; the normalized indicator is low-confidence and the integration has only run against mocked HTTP, never the live service.
- **Not built:** COM-port/esptool hardware inspector, Playwright end-to-end tests, a combined "all sources" view, periodic automatic diagnostics, user accounts.
- **Simulator:** simplified solar, battery and cloud models; no Peukert or temperature effects.
- **SQLite concurrency:** transactions start with a deferred BEGIN (required for correct SAVEPOINT behaviour). Simultaneous writers (device ingest, simulator, diagnostics) rely on a 5 s busy timeout; only the simulator retries a locked write. A burst of concurrent writers can still return an error that the client should retry.
- **Unauthenticated lookups:** the device endpoints do not rate-limit requests for unknown device IDs; keys are 256-bit so guessing is infeasible, but the lookups themselves are unmetered.
- **Fault identity:** two rules that emit the same fault name on one pole are merged into one fault in incident evidence.
