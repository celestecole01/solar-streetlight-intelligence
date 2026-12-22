"""Device authentication helpers. API keys are stored only as SHA-256 hashes (keys are 256-bit random,
so a fast hash is adequate). Comparison is constant-time. Signature helpers are provided for the
Stage 4 firmware but are NOT yet wired into an endpoint."""
import hashlib
import hmac
import secrets


def hash_api_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def generate_api_key() -> tuple[str, str]:
    key = "ssi_" + secrets.token_urlsafe(32)
    return key, hash_api_key(key)


def verify_api_key(presented: str | None, stored_hash: str | None) -> bool:
    if not presented or not stored_hash:
        return False
    return hmac.compare_digest(hash_api_key(presented), stored_hash)


def sign_body(secret: str, timestamp: int, body: bytes) -> str:
    msg = str(timestamp).encode() + b"." + body
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


def verify_signature(secret: str, timestamp: int, body: bytes, signature: str, now: float,
                     tolerance_sec: int = 300) -> bool:
    if abs(now - timestamp) > tolerance_sec:
        return False
    return hmac.compare_digest(sign_body(secret, timestamp, body), signature or "")


def check_request_signature(secret: str | None, ts_header: str | None, sig_header: str | None, body: bytes,
                            now: float, required: bool, tolerance_sec: int = 300) -> tuple[bool, str]:
    """Optional request signing. `secret` is the device's stored API-key hash (the device derives the same
    value as SHA-256(api_key)). Returns (ok, reason). Unsigned requests pass only when not required."""
    if not ts_header and not sig_header:
        return (not required, "signature required" if required else "unsigned request accepted")
    try:
        ts = int(ts_header or "")
    except ValueError:
        return False, "invalid X-SSI-Timestamp"
    if not secret or not sig_header:
        return False, "missing signature"
    if not verify_signature(secret, ts, body, sig_header, now, tolerance_sec):
        return False, "invalid or expired signature"
    return True, "ok"
