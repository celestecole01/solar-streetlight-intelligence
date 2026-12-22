# KTU demonstration guide (12 steps, software only)

1. **Launch:** `.\scripts\setup.ps1`, `.\scripts\doctor.ps1`, `.\scripts\run.ps1`. Open http://127.0.0.1:5173.
2. **Capabilities:** Reports and Operations shows system status; Hardware lab lists optional tools.
3. **Start the six-pole twin:** Live Telemetry, choose 360x, Start simulator.
4. **Observe telemetry:** gauges and chart update over the live stream; the banner states the data is simulated.
5. **Inject a panel fault:** fault injector, TWIN-03, `panel_soiling`, severity 0.8.
6. **Energy deviation:** Energy page, compute daily energy for several poles; the peer table shows TWIN-03 below its peers.
7. **Trigger diagnostics:** Fleet Command, Run diagnostics (needs some hours of simulated time; use 360x).
8. **Inspect the incident:** Incidents page: probable cause, linked symptoms, ruled-out causes, checklist.
9. **Work order:** Create work order, assign, start, add a note, close with an outcome. KPIs update.
10. **Dimming schedule:** Energy page, optimize and apply to a virtual pole (confirmation required).
11. **History and firmware:** compare buckets across days; upload an ELF in Hardware and Firmware.
12. **Report and backup:** download the PDF; create and verify a database backup.

Then demonstrate the physical node separately using `docs/hardware_validation.md`. Do not present virtual results as hardware results.
