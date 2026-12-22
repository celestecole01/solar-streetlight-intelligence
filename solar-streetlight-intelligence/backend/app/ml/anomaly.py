"""Experimental multivariate anomaly detection (Isolation Forest), chronological split, explainable deviations.

Models are ALWAYS experimental. Synthetic-data metrics are algorithm checks, not field accuracy."""
import hashlib
import statistics
from pathlib import Path

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

FEATURES = ["clear_sky_ratio", "peer_residual_pct", "consumed_wh", "runtime_hours", "charge_hours", "data_coverage_pct"]


def chronological_split(rows: list[dict], train_frac: float = 0.7, key: str = "date") -> tuple[list, list]:
    if not 0.1 <= train_frac <= 0.9:
        raise ValueError("train_frac must be within [0.1, 0.9]")
    ordered = sorted(rows, key=lambda r: r[key])
    cut = int(len(ordered) * train_frac)
    train, test = ordered[:cut], ordered[cut:]
    if train and test and max(r[key] for r in train) > min(r[key] for r in test):
        raise AssertionError("temporal leakage")
    return train, test


def _matrix(rows, features):
    return np.array([[r[f] for f in features] for r in rows], dtype=float)


def train(rows: list[dict], features: list[str] = FEATURES, contamination: float = 0.05, seed: int = 0,
          train_frac: float = 0.7, min_samples: int = 60, dataset_origin: str = "unspecified",
          validation_kind: str = "none") -> dict:
    complete = [r for r in rows if all(r.get(f) is not None for f in features)]
    if len(complete) < min_samples:
        raise ValueError(f"need at least {min_samples} complete samples, have {len(complete)}")
    tr, te = chronological_split(complete, train_frac)
    Xtr = _matrix(tr, features)
    scaler = StandardScaler().fit(Xtr)                      # fit on TRAIN ONLY
    params = {"n_estimators": 200, "contamination": contamination, "random_state": seed}
    model = IsolationForest(**params).fit(scaler.transform(Xtr))
    tr_scores = -model.score_samples(scaler.transform(Xtr))
    threshold = float(np.quantile(tr_scores, 1 - contamination))
    return {"model": model, "scaler": scaler, "features": list(features), "threshold": threshold,
            "metadata": {"algorithm": "IsolationForest", "params": params, "n_train": len(tr), "n_test": len(te),
                         "train_interval": [tr[0]["date"], tr[-1]["date"]],
                         "test_interval": [te[0]["date"], te[-1]["date"]] if te else None,
                         "dataset_origin": dataset_origin, "validation_kind": validation_kind,
                         "is_experimental": True, "threshold": threshold,
                         "feature_mean": dict(zip(features, scaler.mean_.tolist())),
                         "feature_std": dict(zip(features, scaler.scale_.tolist())),
                         "limitations": ["Experimental model; unvalidated against technician-confirmed field labels.",
                                         "Scores indicate statistical unusualness, not fault probability."]},
            "train_rows": tr, "test_rows": te}


def score(bundle: dict, row: dict) -> dict:
    f = bundle["features"]
    x = bundle["scaler"].transform(_matrix([row], f))
    s = float(-bundle["model"].score_samples(x)[0])
    z = x[0]
    order = np.argsort(-np.abs(z))
    contrib = [{"feature": f[i], "z_score": round(float(z[i]), 2), "value": row[f[i]]} for i in order[:3]]
    return {"anomaly_score": round(s, 4), "is_anomaly": s > bundle["threshold"], "threshold": bundle["threshold"],
            "top_feature_deviations": contrib, "model_is_experimental": True,
            "explanation": "Features listed deviate most from the training baseline (z-scores); this is not a causal explanation."}


def evaluate(bundle: dict, labelled: list[dict] | None) -> dict:
    """labelled: rows with boolean 'label' (True = confirmed fault). Without labels no accuracy is reported."""
    if not labelled:
        return {"available": False, "reason": "No technician-confirmed labels; accuracy cannot be reported."}
    tp = fp = tn = fn = 0
    for r in labelled:
        pred = score(bundle, r)["is_anomaly"]
        tp += pred and r["label"]; fp += pred and not r["label"]
        tn += (not pred) and not r["label"]; fn += (not pred) and r["label"]
    P = tp + fp; Pos = tp + fn; N = fp + tn
    return {"available": True, "n": len(labelled), "confusion_matrix": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
            "precision": tp / P if P else None, "recall": tp / Pos if Pos else None,
            "false_alert_rate": fp / N if N else None, "threshold": bundle["threshold"],
            "note": "Calibration beyond the single threshold is not claimed."}


def drift(bundle: dict, recent_rows: list[dict], z_limit: float = 1.0) -> dict:
    f = bundle["features"]
    out = {}
    for i, name in enumerate(f):
        vals = [r[name] for r in recent_rows if r.get(name) is not None]
        if len(vals) < 5:
            out[name] = {"status": "insufficient_data"}
            continue
        mean0, std0 = bundle["scaler"].mean_[i], bundle["scaler"].scale_[i] or 1.0
        shift = (statistics.fmean(vals) - mean0) / std0
        out[name] = {"mean_shift_in_train_std": round(float(shift), 2), "drifted": abs(shift) > z_limit}
    return {"features": out, "any_drift": any(v.get("drifted") for v in out.values())}


def save(bundle: dict, directory: Path, name: str) -> dict:
    import joblib
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.joblib"
    joblib.dump({k: bundle[k] for k in ("model", "scaler", "features", "threshold", "metadata")}, path)
    return {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def load(path: Path, expected_sha256: str) -> dict:
    """Pickle-based artifacts are loaded only after the stored SHA-256 matches (tamper check)."""
    import joblib
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected_sha256:
        raise ValueError("model artifact hash mismatch; refusing to load")
    return joblib.load(path)


def synthetic_dataset(seed: int = 0, n_days: int = 120, poles: int = 6, fault_pole: int = 2, fault_start: int = 85) -> list[dict]:
    """Synthetic daily features with an injected degradation. FOR ALGORITHM TESTING ONLY."""
    rng = np.random.default_rng(seed)
    rows = []
    for d in range(n_days):
        for p in range(poles):
            faulty = (p == fault_pole and d >= fault_start)
            rows.append({"date": d, "uid": f"SYN-{p+1}", "label": faulty,
                         "clear_sky_ratio": float(rng.normal(0.8, 0.04) * (0.6 if faulty else 1)),
                         "peer_residual_pct": float(rng.normal(0, 4) + (-30 if faulty else 0)),
                         "consumed_wh": float(rng.normal(55, 3)), "runtime_hours": float(rng.normal(11, 0.4)),
                         "charge_hours": float(rng.normal(8, 0.6)), "data_coverage_pct": float(np.clip(rng.normal(97, 2), 0, 100))})
    return rows
