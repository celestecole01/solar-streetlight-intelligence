# Security notes

- **Binding:** backend and frontend bind to 127.0.0.1 by default. Exposing the backend to a LAN for the ESP32 is a deliberate step.
- **Device authentication:** per-device API key (256-bit random), stored only as a SHA-256 hash, compared in constant time. Unknown device and wrong key return the same 401.
- **Request signing (optional):** `X-SSI-Timestamp` + `X-SSI-Signature` = HMAC-SHA256 over `"<timestamp>." + body`, keyed with SHA-256(api_key). Tolerance 300 s. Set `SSI_REQUIRE_SIGNATURE=true` to make it mandatory. This gives integrity and replay-window protection; it does **not** encrypt traffic. The prototype uses plain HTTP on a trusted LAN. Replays inside the window are harmless because ingestion is idempotent.
- **Remote configuration limits:** the node enforces hard limits (max PWM 100 %, battery cutoff floor 10.5 V, over-temperature cutoff) that remote updates cannot lower. The server also validates every shadow change and audits it.
- **Admin routes:** open on localhost unless `SSI_ADMIN_TOKEN` is set. The token is sent as `X-Admin-Token` and stored in browser localStorage, which is acceptable only for a local project.
- **Audit log:** hash-chained; `GET /system/audit/verify` detects edits to earlier rows. It does not stop someone with database access from rewriting the whole chain.
- **Uploads:** firmware files are size-limited, stored under server-generated names and never executed.
- **Rule DSL:** no `eval`/`exec`, no calls, limits on length, tokens, depth and evaluation steps.
- **ML artifacts:** pickle-based; loaded only if the stored SHA-256 matches.
- **Known gaps:** no TLS, no per-user accounts or roles, in-memory rate limiting (single process), RAM-only device buffer.
