# Solar Streetlight Intelligence (SSI)

AI-powered monitoring, Digital Twin, diagnostics and predictive-maintenance platform for solar streetlights.
KTU 2024 scheme B.Tech CSE Mini Project (PCXXP608). Local-first, software-first; ESP32 is a Stage 4 add-on.

**Status:** all five stages are written. Only parts have been executed (see `docs/implementation_matrix.md`); no hardware has been tested. Start with `docs/setup_windows.md`, then `docs/ktu_demo_guide.md`.

## Quick start (Windows 10/11, PowerShell)
```powershell
.\scripts\setup.ps1     # venv, deps, npm install, migrations, sample fixtures
.\scripts\doctor.ps1    # environment checks
.\scripts\run.ps1       # backend :8000, frontend :5173
.\scripts\stop.ps1      # stops only processes started by run.ps1
```
Backend docs: http://127.0.0.1:8000/docs. Frontend: http://127.0.0.1:5173.

## Tests
```powershell
cd backend; ..\.venv\Scripts\python -m pytest -q
cd frontend; npx tsc --noEmit; npm run build; npm run test
```

## Data provenance
Every record carries `data_source` (`live_esp32`, `virtual_twin`, `csv_import`, `sample_fixture`) and `verification_status`.
Sample and virtual data are never to be presented as verified physical measurements.
