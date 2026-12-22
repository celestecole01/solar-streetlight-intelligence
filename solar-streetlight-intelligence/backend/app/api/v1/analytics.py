from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import check_source, get_device_or_404, require_admin
from app.config import settings
from app.database.session import get_db
from app.ml import anomaly
from app.models import MLModel
from app.services import analytics_service as svc

router = APIRouter(tags=["analytics"])


@router.get("/analytics/maintenance-queue")
def queue(data_source: str = Query(...), db: Session = Depends(get_db)):
    check_source(data_source)
    q = svc.maintenance_queue(db, data_source)
    db.commit()
    return {"data_source": data_source, "queue": q}


@router.get("/om/kpis")
def om_kpis(data_source: str = Query(...), days: int = Query(30, ge=1, le=365), db: Session = Depends(get_db)):
    check_source(data_source)
    return svc.kpis(db, data_source, days)


@router.get("/analytics/{uid}/degradation")
def degradation(uid: str, data_source: str = Query(...), days: int = Query(90, ge=14, le=730), db: Session = Depends(get_db)):
    check_source(data_source)
    return svc.degradation(db, get_device_or_404(uid, db), data_source, days)


def _store(db, bundle, name, source, origin):
    art = anomaly.save(bundle, Path(settings.data_dir) / "model_artifacts", name)
    meta = bundle["metadata"]
    m = MLModel(model_name=name, algorithm="IsolationForest", scope="fleet", dataset_origin=origin,
                sample_count=meta["n_train"] + meta["n_test"], features_json=bundle["features"],
                metrics_json={"threshold": meta["threshold"], "train_interval": meta["train_interval"],
                              "test_interval": meta["test_interval"], "validation_kind": meta["validation_kind"],
                              "limitations": meta["limitations"], "artifact_sha256": art["sha256"], "params": meta["params"]},
                artifact_path=art["path"], data_source=source, is_experimental=True)
    db.add(m); db.flush()
    return m


@router.post("/ml/train", dependencies=[Depends(require_admin)])
def train(data_source: str = Query(...), db: Session = Depends(get_db)):
    check_source(data_source)
    rows = svc.ml_feature_rows(db, data_source)
    try:
        bundle = anomaly.train(rows, dataset_origin=f"energy_records:{data_source}", validation_kind="none")
    except ValueError as e:
        raise HTTPException(422, f"{e}. Generate more daily energy records first.")
    m = _store(db, bundle, f"iforest_{data_source}_{datetime.utcnow():%Y%m%d%H%M%S}", data_source, f"energy_records:{data_source}")
    db.commit()
    return {"model_id": m.id, "experimental": True, "metrics": m.metrics_json,
            "evaluation": anomaly.evaluate(bundle, None)}


@router.post("/ml/selftest", dependencies=[Depends(require_admin)])
def selftest(db: Session = Depends(get_db)):
    """Algorithm check on SYNTHETIC data with injected degradation. Not a field accuracy figure."""
    rows = anomaly.synthetic_dataset(seed=1)
    bundle = anomaly.train(rows, contamination=0.02, dataset_origin="synthetic_generator", validation_kind="synthetic")
    ev = anomaly.evaluate(bundle, bundle["test_rows"])
    m = _store(db, bundle, f"iforest_selftest_{datetime.utcnow():%Y%m%d%H%M%S}", "sample_fixture", "synthetic_generator")
    m.metrics_json = m.metrics_json | {"synthetic_evaluation": ev}
    db.commit()
    return {"model_id": m.id, "evaluation": ev, "warning": "SYNTHETIC validation: these scores describe the algorithm on generated data and are NOT field accuracy."}


@router.get("/ml/models")
def models(db: Session = Depends(get_db)):
    return [{"id": m.id, "name": m.model_name, "algorithm": m.algorithm, "samples": m.sample_count, "features": m.features_json,
             "metrics": m.metrics_json, "dataset_origin": m.dataset_origin, "data_source": m.data_source,
             "experimental": m.is_experimental, "trained_at": m.trained_at.isoformat() + "Z"}
            for m in db.execute(select(MLModel).order_by(MLModel.id.desc())).scalars()]
