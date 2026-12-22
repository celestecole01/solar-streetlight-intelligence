"""Transparent 0-100 maintenance priority. Every component is returned; ML can only ADD (max 5 points)."""
SEV_POINTS = {"LOW": 5, "MEDIUM": 12, "HIGH": 22, "CRITICAL": 30}
RISK_POINTS = {"low": 0, "medium": 10, "high": 20}
SCORE_VERSION = "priority_v1"


def priority_score(severity: str, open_hours: float, blackout_risk: str | None, recurrence_30d: int,
                   zone_criticality: float, confidence: float, ml_anomaly_score: float | None = None,
                   ml_threshold: float | None = None) -> dict:
    parts = {
        "severity": SEV_POINTS[severity],
        "duration": round(15 * min(max(open_hours, 0) / 48.0, 1.0), 2),
        "blackout_risk": RISK_POINTS.get(blackout_risk or "low", 0),
        "recurrence": round(10 * min(max(recurrence_30d, 0) / 3.0, 1.0), 2),
        "zone_criticality": round(10 * min(max(zone_criticality, 0), 10) / 10.0, 2),
        "evidence_confidence": round(10 * min(max(confidence, 0), 1), 2),
    }
    ml = 0.0
    if ml_anomaly_score is not None and ml_threshold:
        ml = round(5 * min(max((ml_anomaly_score - ml_threshold) / ml_threshold, 0), 1), 2)
    parts["experimental_ml"] = ml
    total = round(min(100.0, sum(parts.values())), 1)
    return {"score": total, "breakdown": parts, "version": SCORE_VERSION,
            "notes": ["ML contribution is experimental, capped at 5 points, and can never lower a score."]}


def rank_queue(items: list[dict]) -> list[dict]:
    """Verified critical faults always outrank everything else regardless of score."""
    def key(i):
        top = i["severity"] == "CRITICAL" and i.get("verification_status") in ("verified", "user_confirmed")
        return (1 if top else 0, i["priority"]["score"])
    return sorted(items, key=key, reverse=True)
