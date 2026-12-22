# Installation (Windows 10/11)

Prerequisites: Python 3.11+, Node.js 20+, PowerShell. Optional: PlatformIO (for the ESP32), a C compiler (host firmware tests).

```powershell
.\scripts\setup.ps1      # venv, backend deps, npm install, migrations (0001, 0002), sample fixtures
.\scripts\doctor.ps1     # environment check
.\scripts\run.ps1        # backend :8000 and frontend :5173
.\scripts\stop.ps1
```
Tests: `cd backend; ..\.venv\Scripts\python -m pytest -q` and `cd frontend; npx tsc --noEmit; npm run build; npm run test`.
Firmware logic tests: `make -C firmware/esp32/test/native test` (needs gcc/make, for example via MSYS2) or run the pytest module `tests/test_firmware_core.py`.
Firmware build: `cd firmware/esp32; pio run`.
