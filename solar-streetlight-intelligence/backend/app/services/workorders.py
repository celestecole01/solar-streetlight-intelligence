"""Work-order workflow rules (pure)."""
TRANSITIONS = {"open": {"assigned"}, "assigned": {"in_progress", "open"}, "in_progress": {"assigned"},
               "verified_closed": set()}
OUTCOMES = ("true_fault", "false_positive", "sensor_issue")


def check_transition(cur: str, new: str, assigned_to: str | None) -> str | None:
    """Return an error message or None. Closing goes through close_check, not through here."""
    if new == "verified_closed":
        return "use the close endpoint, which requires a technician outcome"
    if new not in TRANSITIONS.get(cur, set()) and new != cur:
        return f"cannot move from {cur} to {new}"
    if new in ("assigned", "in_progress") and not assigned_to:
        return "assign a technician first"
    return None


def close_check(cur: str, status_in_progress_required: bool, outcome: str | None, notes: str | None) -> str | None:
    if cur == "verified_closed":
        return "work order already closed"
    if outcome not in OUTCOMES:
        return f"outcome must be one of {OUTCOMES}"
    if cur != "in_progress" and status_in_progress_required:
        return "work order must be in_progress before closing"
    if not (notes or "").strip():
        return "resolution notes are required to close"
    return None


def incident_effect(outcome: str) -> dict:
    """What closing does to the linked incident."""
    return {"true_fault": {"status": "resolved", "verification_status": "user_confirmed"},
            "false_positive": {"status": "resolved", "verification_status": "unavailable"},
            "sensor_issue": {"status": "resolved", "verification_status": "user_confirmed"}}[outcome]
