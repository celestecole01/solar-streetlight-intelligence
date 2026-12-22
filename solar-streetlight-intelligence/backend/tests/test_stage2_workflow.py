"""Full vertical workflow: telemetry -> rule -> triage -> incident -> priority -> work order -> closure -> KPI.
Requires SQLAlchemy/FastAPI (run on the project machine)."""
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app import state
from app.config import settings

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from generate_sample_data import minimal_elf  # noqa: E402

API = "/api/v1"
VT = {"data_source": "virtual_twin"}


@pytest.fixture()
def world(client, factory, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{(tmp_path / 't.db').as_posix()}")
    assert client.post(f"{API}/simulator/faults", json={"uid": "TWIN-03", "fault_type": "panel_soiling", "severity": 0.8}).status_code == 200
    assert client.post(f"{API}/simulator/faults", json={"uid": "TWIN-02", "fault_type": "led_open_circuit", "severity": 1.0}).status_code == 200
    with factory() as db:
        state.runner.step_once(db, 36 * 60)
    return client


def by_uid(client):
    return {i["uid"]: i for i in client.get(f"{API}/incidents", params=VT).json()}


def test_seed_rules_present(client):
    rules = client.get(f"{API}/rules").json()
    assert len(rules) == 11 and all(r["enabled"] for r in rules)


def test_end_to_end_workflow(world):
    c = world
    run1 = c.post(f"{API}/diagnostics/run", params=VT).json()
    assert run1["incidents_created"] >= 2 and run1["poles_evaluated"] == 6
    inc = by_uid(c)
    assert inc["TWIN-03"]["root_cause_type"] == "panel_soiling_or_shading"
    assert inc["TWIN-02"]["root_cause_type"] == "led_open_or_driver"
    assert "TWIN-01" not in inc and all(i["probable"] and i["verification_status"] == "inferred" for i in inc.values())
    run2 = c.post(f"{API}/diagnostics/run", params=VT).json()
    assert run2["incidents_created"] == 0 and run2["faults_created"] == 0                           # idempotent, no duplicates

    detail = c.get(f"{API}/incidents/{inc['TWIN-03']['id']}").json()
    assert detail["evidence"]["checklist"] and detail["evidence"]["ruled_out"] and detail["linked_faults"]
    assert detail["linked_faults"][0]["condition"].startswith("WHEN")

    assert c.post(f"{API}/incidents/{inc['TWIN-03']['id']}/acknowledge").json()["status"] == "acknowledged"
    assert c.post(f"{API}/incidents/{inc['TWIN-03']['id']}/acknowledge").status_code == 409

    q = c.get(f"{API}/analytics/maintenance-queue", params=VT).json()["queue"]
    assert q and set(q[0]["priority"]["breakdown"]) >= {"severity", "duration", "blackout_risk", "recurrence", "zone_criticality", "evidence_confidence", "experimental_ml"}
    assert [x["priority"]["score"] for x in q] == sorted([x["priority"]["score"] for x in q], reverse=True)

    iid = inc["TWIN-03"]["id"]
    wo = c.post(f"{API}/work-orders", json={"incident_id": iid}).json()
    assert wo["status"] == "open" and wo["checklist"] and c.post(f"{API}/work-orders", json={"incident_id": iid}).status_code == 409
    wid = wo["id"]
    assert c.post(f"{API}/work-orders/{wid}/status", json={"status": "in_progress"}).status_code == 409   # not assigned
    assert c.patch(f"{API}/work-orders/{wid}/assign", json={"technician": "Anil"}).json()["status"] == "assigned"
    assert c.post(f"{API}/work-orders/{wid}/close", json={"outcome": "true_fault", "notes": "x"}).status_code == 409   # not in progress
    assert c.post(f"{API}/work-orders/{wid}/status", json={"status": "in_progress"}).json()["started_at"]
    c.post(f"{API}/work-orders/{wid}/notes", json={"text": "Panel covered in dust"})
    c.post(f"{API}/work-orders/{wid}/parts", json={"name": "Cleaning kit", "quantity": 1})
    assert c.post(f"{API}/work-orders/{wid}/close", json={"outcome": "unknown", "notes": "x"}).status_code == 422
    closed = c.post(f"{API}/work-orders/{wid}/close", json={"outcome": "true_fault", "notes": "Cleaned panel", "estimated_wh_recovered": 40}).json()
    assert closed["status"] == "verified_closed" and closed["estimated_wh_is_estimate"] and len(closed["notes"]) == 1
    after = c.get(f"{API}/incidents/{iid}").json()
    assert after["status"] == "resolved" and after["verification_status"] == "user_confirmed"

    k = c.get(f"{API}/om/kpis", params=VT).json()
    assert k["confirmed_failures"] == 1 and k["mtbf_hours"] is None and k["estimated_wh_recoverable"] == 40
    assert c.get(f"{API}/om/kpis", params={"data_source": "live_esp32"}).json()["confirmed_failures"] == 0   # sources not mixed


def test_rule_studio_endpoints(world):
    c = world
    bad = c.post(f"{API}/rules/validate", json={"source": "WHEN battery_v < 11 FAULT_X, LOW"}).json()
    assert not bad["valid"] and bad["errors"][0]["line"] == 1 and bad["errors"][0]["column"] > 1
    src = "WHEN led_state AND led_current_ratio < 0.1 FOR 5m THEN FAULT_LED_OPEN, HIGH"
    before = len(c.get(f"{API}/incidents", params=VT).json())
    t = c.post(f"{API}/rules/test", json={"source": src, "uid": "TWIN-02", "data_source": "virtual_twin", "hours": 72}).json()
    assert t["dry_run"] and t["trigger_count"] >= 1 and t["incidents_created"] == 0
    assert len(c.get(f"{API}/incidents", params=VT).json()) == before
    r = c.post(f"{API}/rules", json={"name": "Custom LED open", "source": src}).json()
    assert r["version"] == 1
    r2 = c.put(f"{API}/rules/{r['id']}", json={"name": "Custom LED open", "source": src.replace("0.1", "0.2")}).json()
    assert r2["version"] == 2 and len(c.get(f"{API}/rules/{r['id']}/history").json()) == 2
    assert c.patch(f"{API}/rules/{r['id']}/enabled", json={"enabled": False}).json()["enabled"] is False
    assert c.post(f"{API}/rules", json={"name": "Broken rule", "source": "WHEN"}).status_code == 422


def test_reports_backup_firmware_ml(world, tmp_path):
    c = world
    day = datetime.fromtimestamp(state.runner.fleet.t0, ZoneInfo("Asia/Kolkata")).date().isoformat()
    for uid in ("TWIN-01", "TWIN-02"):
        assert c.get(f"{API}/devices/{uid}/energy/daily", params={"day": day, **VT}).status_code == 200
    pdf = c.get(f"{API}/reports/fleet.pdf", params=VT)
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"
    assert c.get(f"{API}/reports/fleet.csv", params=VT).text.splitlines()[1].startswith("virtual_twin,")
    bk = c.post(f"{API}/system/backup").json()
    assert bk["verified"] and bk["table_counts"]["streetlights"] >= 6
    assert c.post(f"{API}/system/backups/{Path(bk['path']).name}/verify").json()["verified"]
    assert c.post(f"{API}/system/backups/..%2Fx/verify").status_code in (404, 422)

    elf = minimal_elf()
    up = c.post(f"{API}/firmware/upload", files={"file": ("a.elf", elf, "application/octet-stream")}).json()
    up2 = c.post(f"{API}/firmware/upload", files={"file": ("b.elf", elf + b"x", "application/octet-stream")}).json()
    assert up["format"] == "elf" and up["architecture"] == "Xtensa"
    assert c.post(f"{API}/firmware/compare", json={"a": up["id"], "b": up2["id"]}).json()["size_delta"] == 1

    st = c.post(f"{API}/ml/selftest").json()
    assert "SYNTHETIC" in st["warning"] and st["evaluation"]["available"]
    models = c.get(f"{API}/ml/models").json()
    assert models and all(m["experimental"] for m in models)
    assert c.post(f"{API}/ml/train", params=VT).status_code == 422          # not enough daily records: refuses, no fake model


def test_audit_chain_intact_after_workflow(world, factory):
    from app.core.audit import verify_chain
    world.post(f"{API}/diagnostics/run", params=VT)
    world.post(f"{API}/rules", json={"name": "Chain check", "source": "WHEN led_state THEN FAULT_X, LOW"})
    with factory() as db:
        assert verify_chain(db)["valid"]
