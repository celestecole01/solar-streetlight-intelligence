"""Peer benchmarking (spec 5.16). Compares normalized yield only among compatible poles."""
import statistics


def _compatible(a: dict, b: dict, rating_tol: float, az_tol: float) -> bool:
    if abs(a["panel_rated_w"] - b["panel_rated_w"]) > rating_tol * a["panel_rated_w"]:
        return False
    if a.get("azimuth_deg") is not None and b.get("azimuth_deg") is not None:
        d = abs(a["azimuth_deg"] - b["azimuth_deg"]) % 360
        if min(d, 360 - d) > az_tol:
            return False
    return True


def peer_compare(poles: list[dict], min_peers: int = 3, rating_tol: float = 0.25, az_tol: float = 30.0,
                 isolated_threshold: float = -0.15, min_coverage_pct: float = 70.0) -> list[dict]:
    """poles: dicts with uid, generated_wh, panel_rated_w, coverage_pct, optional azimuth_deg."""
    results = []
    for p in poles:
        entry = {"uid": p["uid"], "normalized_yield_wh_per_w": None, "peer_median": None,
                 "residual_pct": None, "status": "", "peers_used": 0, "limitations": [
                     "Peer comparison alone cannot identify a damaged panel.",
                     "Compares installed-power-normalized yield; no measured irradiance is applied."]}
        if p["coverage_pct"] < min_coverage_pct:
            entry["status"] = "insufficient_data_coverage"
            results.append(entry)
            continue
        y = p["generated_wh"] / p["panel_rated_w"]
        peers = [q for q in poles if q["uid"] != p["uid"] and q["coverage_pct"] >= min_coverage_pct
                 and _compatible(p, q, rating_tol, az_tol)]
        entry["normalized_yield_wh_per_w"] = round(y, 4)
        entry["peers_used"] = len(peers)
        if len(peers) < min_peers:
            entry["status"] = "insufficient_peers"
        else:
            med = statistics.median(q["generated_wh"] / q["panel_rated_w"] for q in peers)
            entry["peer_median"] = round(med, 4)
            res = (y - med) / med if med > 0 else 0.0
            entry["residual_pct"] = round(100 * res, 2)
            entry["status"] = "isolated_deviation" if res <= isolated_threshold else "within_peer_range"
        results.append(entry)
    return results
