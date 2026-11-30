"""Layanan inferensi model Random Forest hasil KDD Tahap 4 & 5."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

import joblib
import numpy as np

from .config import ML_MODELS_DIR, MODEL_METADATA_PATH, PREDICTION_HORIZONS


def compute_status(occupied: int, capacity: int, warning_pct: int, critical_pct: int) -> str:
    if capacity <= 0:
        return "tersedia"
    pct = (occupied / capacity) * 100.0
    if pct >= 100.0:
        return "penuh"
    if pct >= critical_pct:
        return "hampir_penuh"
    if pct >= warning_pct:
        return "waspada"
    return "tersedia"


class ParkingMLService:
    """Memuat artefak `.joblib` Random Forest dan menjalankan prediksi multi-horizon."""

    def __init__(self) -> None:
        self.metadata: dict[str, Any] = json.loads(
            MODEL_METADATA_PATH.read_text(encoding="utf-8")
        )
        self.feature_columns: dict[str, list[str]] = self.metadata["feature_columns"]
        self.target_mode: dict[str, str] = self.metadata["target_formulation"]
        self.models: dict[tuple[str, int], Any] = {}

        # Mapping frontend VehicleType ("motor"/"mobil") <-> model artifact prefix ("motor"/"car")
        for ui_type, artifact_key in (("motor", "motor"), ("mobil", "car")):
            for h in PREDICTION_HORIZONS:
                fname = self.metadata["model_files"][artifact_key][f"t+{h}"]
                self.models[(ui_type, h)] = joblib.load(ML_MODELS_DIR / fname)

    def predict_vehicle(
        self,
        ui_vehicle_type: str,
        feature_map: dict[str, float],
        current_occupied: int,
        capacity: int,
        thresholds: dict[str, int],
        now_wib: datetime,
        is_off_hours: bool,
    ) -> dict[str, Any]:
        artifact_key = "motor" if ui_vehicle_type == "motor" else "car"
        feat_cols = self.feature_columns[artifact_key]
        mode = self.target_mode[artifact_key]

        x_vec = np.array([[float(feature_map[c]) for c in feat_cols]], dtype=float)
        horizons_out: dict[int, dict[str, Any]] = {}

        for h in PREDICTION_HORIZONS:
            if is_off_hours:
                pred_occ = current_occupied
            else:
                mdl = self.models[(ui_vehicle_type, h)]
                raw_out = float(mdl.predict(x_vec)[0])
                raw_occ = (current_occupied + raw_out) if mode == "delta" else raw_out
                pred_occ = int(round(np.clip(raw_occ, 0.0, float(capacity))))

            pred_avail = max(0, capacity - pred_occ)
            pred_pct = int(round((pred_occ / capacity) * 100)) if capacity > 0 else 0
            status = compute_status(
                pred_occ,
                capacity,
                thresholds["warningPct"],
                thresholds["criticalPct"],
            )

            est_full: int | None = None
            if not is_off_hours:
                if pred_occ >= capacity or current_occupied >= capacity:
                    est_full = 0
                else:
                    delta_h = pred_occ - current_occupied
                    if delta_h > 0:
                        rate_per_min = delta_h / float(h)
                        mins = int(round((capacity - current_occupied) / rate_per_min))
                        if 0 < mins <= 120:
                            est_full = mins

            target_dt = now_wib + timedelta(minutes=h)
            horizons_out[h] = {
                "horizonMinutes": h,
                "targetTimeLabel": f"{target_dt.strftime('%H:%M')} WIB",
                "predictedOccupied": pred_occ,
                "predictedAvailable": pred_avail,
                "predictedPct": pred_pct,
                "status": status,
                "estimatedMinutesToFull": est_full,
            }

        return {
            "vehicleType": ui_vehicle_type,
            "modelName": "Random Forest Regression",
            "horizons": horizons_out,
        }
