"""Cross-language checks: the C firmware core must agree with the Python backend."""
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.core.security import check_request_signature, hash_api_key, sign_body
from app.schemas.device import IngestBatch

NATIVE = Path(__file__).resolve().parents[2] / "firmware" / "esp32" / "test" / "native"
pytestmark = pytest.mark.skipif(shutil.which("gcc") is None and shutil.which("cc") is None, reason="no C compiler")


@pytest.fixture(scope="module")
def binary(tmp_path_factory):
    out = tmp_path_factory.mktemp("fw") / "test_core"
    core = NATIVE.parent.parent / "lib" / "ssi_core"
    cc = shutil.which("gcc") or shutil.which("cc")
    subprocess.run([cc, "-std=c99", "-Wall", "-Wextra", "-Werror", "-I", str(core), str(NATIVE / "test_core.c"),
                    str(core / "ssi_core.c"), str(core / "ssi_sha256.c"), "-lm", "-o", str(out)], check=True)
    return out


def test_c_unit_tests_pass(binary):
    r = subprocess.run([str(binary)], capture_output=True, text=True)
    assert r.returncode == 0 and " 0 failures" in r.stdout, r.stdout


@pytest.fixture(scope="module")
def emitted(binary):
    out = subprocess.run([str(binary), "emit"], capture_output=True, text=True, check=True).stdout.splitlines()
    return {l.split(" ", 1)[0]: l.split(" ", 1)[1] for l in out if l.startswith(("BODY ", "KEY ", "SIG "))}


def test_firmware_json_is_accepted_by_the_server_schema(emitted):
    batch = IngestBatch.model_validate_json(emitted["BODY"])
    r = batch.readings[0]
    assert r.boot_id == "bcafe0001-3" and r.sequence_no == 7 and r.led_state is True and r.rssi_dbm == -58
    assert r.recorded_at == datetime(2026, 6, 21, 0, 0, 0, 500000, tzinfo=timezone.utc)
    assert abs(r.solar_w - 18.2 * 0.61) < 1e-2 and r.temp_c is None


def test_firmware_signature_matches_backend(emitted):
    stored_hash = hash_api_key("ssi_testkey")
    assert emitted["KEY"] == stored_hash                                   # device-derived key == server's stored hash
    body = emitted["BODY"].encode()
    assert emitted["SIG"] == sign_body(stored_hash, 1782000123, body)
    ok, why = check_request_signature(stored_hash, "1782000123", emitted["SIG"], body, now=1782000130, required=True)
    assert ok, why
    assert not check_request_signature(stored_hash, "1782000123", emitted["SIG"], body + b" ", 1782000130, True)[0]
    assert not check_request_signature(stored_hash, "1782000123", emitted["SIG"], body, 1782009999, True)[0]   # replayed later


def test_signature_policy():
    assert check_request_signature("h", None, None, b"x", time.time(), required=False)[0]
    assert not check_request_signature("h", None, None, b"x", time.time(), required=True)[0]
    assert not check_request_signature("h", "abc", "sig", b"x", time.time(), required=False)[0]    # bad timestamp
    assert not check_request_signature(None, "1", "sig", b"x", 1.0, required=False)[0]
