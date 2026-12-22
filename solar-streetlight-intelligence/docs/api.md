# API (Stage 1b) - base path `/api/v1`

Admin routes need header `X-Admin-Token` only if `SSI_ADMIN_TOKEN` is set (local-only default: open on 127.0.0.1).
Device routes need `X-Device-UID` + `X-API-Key`; wrong uid and wrong key return the same 401.

| Method | Path | Notes |
|---|---|---|
| POST | /devices | Admin. Returns the API key once. |
| GET | /devices, /devices/{uid}/status | Public read. |
| POST | /devices/{uid}/rotate-key | Admin. |
| GET/PUT | /devices/{uid}/shadow, /shadow/desired | PUT is admin. Bumps version. |
| GET | /device/shadow | Device. Desired + delta. |
| POST | /device/shadow/report | Device. `{version, reported}`. |
| POST | /ingest/readings | Device. Batch (max `SSI_MAX_BATCH_SIZE`). Always `live_esp32`. |
| GET | /telemetry/latest?data_source= | Source is mandatory. |
| GET | /devices/{uid}/readings?data_source=&limit= | |
| GET | /stream?data_source= | SSE. Events: `reading`. 15 s heartbeat. |
| POST | /import/csv?default_uid= | Admin. CSV can only be `csv_import` or `sample_fixture`. |
| GET | /devices/{uid}/energy/daily?day=&data_source= | Persists the bucket. |
| GET/POST/DELETE | /simulator/status, start, stop, speed, faults | Admin. Speeds 1, 60, 360. |

| GET | /weather/status | Cached Open-Meteo state per zone. |
| POST | /weather/sync?zone=&force= | Admin. Always 200; per-zone status in the body. |
