from app.core.rate_limit import SlidingWindowLimiter
from app.core.security import generate_api_key, hash_api_key, sign_body, verify_api_key, verify_signature


def test_api_key_roundtrip_and_rejection():
    key, h = generate_api_key()
    assert key.startswith("ssi_") and key not in h and len(h) == 64
    assert verify_api_key(key, h)
    assert not verify_api_key(key + "x", h) and not verify_api_key(None, h) and not verify_api_key(key, None)
    assert hash_api_key(key) == h


def test_signature_and_replay_window():
    sig = sign_body("s3cret", 1000, b"{}")
    assert verify_signature("s3cret", 1000, b"{}", sig, now=1100)
    assert not verify_signature("s3cret", 1000, b"{}", sig, now=2000)       # too old
    assert not verify_signature("s3cret", 1000, b"{ }", sig, now=1100)      # tampered body
    assert not verify_signature("other", 1000, b"{}", sig, now=1100)


def test_sliding_window_limiter():
    now = [0.0]
    lim = SlidingWindowLimiter(3, 60, clock=lambda: now[0])
    assert [lim.allow("a") for _ in range(4)] == [True, True, True, False]
    assert lim.allow("b")
    assert lim.retry_after("a") == 60
    now[0] = 61
    assert lim.allow("a")
    lim.prune()
