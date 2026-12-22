"""Dry-run a compiled rule over historical samples. Never touches the database."""
from . import ast as A
from .runtime import TemporalState, evaluate_condition


def backtest(rule: A.Rule, samples: list[dict], expected_windows: list[tuple[float, float]] | None = None,
             clear_after_sec: float = 0.0, max_gap_sec: float = 300.0, tolerance_sec: float = 3600.0) -> dict:
    """samples: dicts with 't' (epoch s) and DSL fields, ordered by time."""
    st = TemporalState(rule.for_sec, clear_after_sec, max_gap_sec)
    periods: list[dict] = []
    unknown = 0
    for s in samples:
        cond = evaluate_condition(rule, s)
        unknown += cond is None
        ev = st.update(s["t"], cond)
        if ev == "triggered":
            periods.append({"start": st.started_at, "end": None})
        elif ev == "cleared" and periods:
            periods[-1]["end"] = s["t"]
    if periods and periods[-1]["end"] is None and samples:
        periods[-1]["open_at_end"] = True
    result = {"evaluated_samples": len(samples), "unknown_samples": unknown, "triggered_periods": periods,
              "trigger_count": len(periods), "explanation": (
                  f"Rule fired {len(periods)} time(s) over {len(samples)} samples; {unknown} samples had "
                  f"missing inputs and could not satisfy the condition.")}
    if expected_windows is not None:
        def hit(p, w):
            end = p["end"] if p["end"] is not None else float("inf")
            return p["start"] <= w[1] + tolerance_sec and end >= w[0] - tolerance_sec
        false_trig = [p for p in periods if not any(hit(p, w) for w in expected_windows)]
        missed = [w for w in expected_windows if not any(hit(p, w) for p in periods)]
        result.update({"false_trigger_count": len(false_trig), "missed_expected_count": len(missed),
                       "expected_event_count": len(expected_windows)})
    else:
        result.update({"false_trigger_count": None, "missed_expected_count": None, "expected_event_count": None,
                       "note": "No expected events supplied, so false triggers cannot be counted."})
    return result
