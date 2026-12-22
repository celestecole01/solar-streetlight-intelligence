"""O&M KPIs with explicit definitions. Returns None (with a reason) when inputs are not valid enough.

availability = 1 - union(downtime intervals of confirmed true faults) / (period * poles)
MTTR         = mean(closed_at - created_at) over true_fault work orders with closed_at > created_at
MTBF         = (poles*period - downtime) / n_confirmed_failures, only if n >= 2 (a single failure is no basis)
false_alert_rate = false_positive / (closed work orders with an outcome)
estimated_wh_recoverable = sum of per-work-order ESTIMATES (never measurements)"""


def _union_len(intervals: list[tuple[float, float]], lo: float, hi: float) -> float:
    iv = sorted((max(a, lo), min(b, hi)) for a, b in intervals if b > lo and a < hi and b > a)
    total, cur_s, cur_e = 0.0, None, None
    for a, b in iv:
        if cur_e is None or a > cur_e:
            if cur_e is not None:
                total += cur_e - cur_s
            cur_s, cur_e = a, b
        else:
            cur_e = max(cur_e, b)
    return total + ((cur_e - cur_s) if cur_e is not None else 0.0)


def compute_kpis(work_orders: list[dict], period_start: float, period_end: float, pole_count: int) -> dict:
    period = period_end - period_start
    out = {"definitions": {"availability": "1 - downtime/(period*poles), downtime from confirmed true faults only",
                           "mttr_hours": "mean(closed-created) over confirmed true faults",
                           "mtbf_hours": "(poles*period - downtime)/failures, requires >=2 confirmed failures",
                           "false_alert_rate": "false_positive / closed work orders with outcome"},
           "availability": None, "mttr_hours": None, "mtbf_hours": None, "false_alert_rate": None,
           "confirmed_failures": 0, "estimated_wh_recoverable": None, "estimated_wh_is_estimate": True,
           "confirmed_fault_recurrence": 0, "reasons": {}}
    closed = [w for w in work_orders if w.get("outcome") and w.get("closed_at") is not None]
    true_f = [w for w in closed if w["outcome"] == "true_fault"]
    out["confirmed_failures"] = len(true_f)
    if period <= 0 or pole_count <= 0:
        out["reasons"]["all"] = "invalid period or pole count"
        return out
    valid = [w for w in true_f if w["closed_at"] > w["created_at"]]
    per_pole: dict[str, list] = {}
    for w in valid:
        per_pole.setdefault(w["uid"], []).append((w["created_at"], w["closed_at"]))
    downtime = sum(_union_len(iv, period_start, period_end) for iv in per_pole.values())
    if valid or not true_f:
        out["availability"] = round(1 - downtime / (period * pole_count), 6)
    else:
        out["reasons"]["availability"] = "confirmed faults lack valid start/resolution times"
    if valid:
        out["mttr_hours"] = round(sum(w["closed_at"] - w["created_at"] for w in valid) / len(valid) / 3600, 2)
    else:
        out["reasons"]["mttr_hours"] = "no confirmed true faults with valid start and resolution times"
    if len(true_f) >= 2:
        out["mtbf_hours"] = round((pole_count * period - downtime) / len(true_f) / 3600, 2)
    else:
        out["reasons"]["mtbf_hours"] = "fewer than 2 confirmed failures"
    if closed:
        out["false_alert_rate"] = round(sum(w["outcome"] == "false_positive" for w in closed) / len(closed), 4)
    else:
        out["reasons"]["false_alert_rate"] = "no closed work orders with an outcome"
    ests = [w["est_wh"] for w in work_orders if w.get("est_wh") is not None]
    out["estimated_wh_recoverable"] = round(sum(ests), 1) if ests else None
    seen: dict[tuple, int] = {}
    for w in true_f:
        k = (w["uid"], w.get("root_cause"))
        seen[k] = seen.get(k, 0) + 1
    out["confirmed_fault_recurrence"] = sum(1 for c in seen.values() if c >= 2)
    return out
