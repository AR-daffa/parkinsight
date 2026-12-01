"""FastAPI Backend untuk ParkInsight (ML Random Forest + Ingesti Sensor + Dashboard API)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .config import (
    AUTH_SECRET,
    CORS_ORIGINS,
    CORS_ORIGIN_REGEX,
    DEVICE_API_KEY,
)
from .ml_service import ParkingMLService
from .parking_engine import ParkingEngine
from .storage import ParkingStorage

app = FastAPI(
    title="ParkInsight API",
    version="1.0.0",
    description="API pemantauan & prediksi ketersediaan parkir Triguna UIN Jakarta",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_origin_regex=CORS_ORIGIN_REGEX or None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

storage = ParkingStorage()
ml_service = ParkingMLService()
engine = ParkingEngine(storage=storage, ml_service=ml_service)


def _sign_token(user: dict) -> str:
    payload = json.dumps(
        {
            "sub": user["username"],
            "uid": user["id"],
            "role": user["role"],
            "exp": int(time.time()) + 86400,
        }
    ).encode("utf-8")
    b64 = base64.urlsafe_b64encode(payload).decode("ascii")
    sig = hmac.new(AUTH_SECRET.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def _verify_token(token: str) -> dict:
    try:
        b64, sig = token.split(".", 1)
        expected = hmac.new(
            AUTH_SECRET.encode("utf-8"), b64.encode("ascii"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise ValueError("Invalid signature")
        data = json.loads(base64.urlsafe_b64decode(b64.encode("ascii")).decode("utf-8"))
        if int(data.get("exp", 0)) < int(time.time()):
            raise ValueError("Token expired")
        username = str(data["sub"])
        user = storage.get_user_by_username(username)
        if not user or not user["isActive"] or user["role"] != "admin":
            raise ValueError("User unauthorized")
        return user
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Sesi admin tidak valid atau kadaluarsa.") from exc


def require_admin(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Autentikasi admin diperlukan.")
    return _verify_token(authorization.removeprefix("Bearer ").strip())


class LoginRequest(BaseModel):
    username: str
    password: str


class CalibrateRequest(BaseModel):
    vehicle_type: Literal["motor", "mobil"]
    calibrated_occupancy: int = Field(ge=0)
    reason: str = Field(min_length=1, max_length=300)


class ConfigUpdateRequest(BaseModel):
    capacity: int = Field(ge=1)
    warning_pct: int = Field(ge=1, le=99)
    critical_pct: int = Field(ge=2, le=100)


class SensorEventRequest(BaseModel):
    event_id: str = Field(min_length=1, max_length=120)
    device_id: str = Field(min_length=1, max_length=64)
    gate: str = Field(min_length=1, max_length=64)
    vehicle_type: Literal["motor", "mobil"] = "motor"
    direction: Literal["in", "out", "IN", "OUT"]
    count: int = Field(ge=1, le=50)
    duration_ms: int | None = Field(default=None, ge=0, le=60000)
    event_timestamp: str


class SensorConfigUpdateRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=80)
    vehicle_type: Literal["motor", "mobil"] = "motor"
    detection_mode: Literal["auto", "motor", "mobil"] = "auto"
    mobil_threshold_ms: int = Field(default=600, ge=100, le=10000)
    gate_in: str = Field(min_length=1, max_length=64)
    gate_out: str = Field(min_length=1, max_length=64)
    pin_in: int = Field(ge=0, le=39)
    pin_out: int = Field(ge=0, le=39)
    cooldown_ms: int = Field(ge=200, le=30000)
    enabled: bool = True


class SensorConfigCreateRequest(SensorConfigUpdateRequest):
    device_id: str = Field(min_length=1, max_length=64)


class SensorHeartbeatRequest(BaseModel):
    ip_address: str | None = Field(default=None, max_length=64)
    rssi: int | None = Field(default=None, ge=-120, le=0)


@app.get("/")
def root() -> dict:
    return {
        "service": "ParkInsight API",
        "status": "ok",
        "health": "/api/v1/health",
        "docs": "/docs",
    }


@app.get("/api/v1/health")
def health() -> dict:
    return {
        "status": "ok",
        "database": "supabase_postgres" if storage.is_postgres else "sqlite",
        "model_version": ml_service.metadata.get("model_version"),
        "loaded_models": len(ml_service.models),
        "dataset_rows": len(engine.occ_df),
    }


@app.get("/api/v1/dashboard/summary")
def dashboard_summary() -> dict:
    return engine.get_dashboard_summary()


@app.get("/api/v1/dashboard/trends")
def dashboard_trends(
    date: str | None = Query(default=None),
    granularity: Literal["minute", "hour", "day"] = Query(default="hour"),
) -> dict:
    return engine.get_dashboard_trends(date=date, granularity=granularity)


@app.get("/api/v1/dashboard/forecast")
def dashboard_forecast(
    vehicle_type: Literal["motor", "mobil"] = Query(default="motor"),
    day: str = Query(default="today"),
    time: str = Query(default="08:30"),
) -> dict:
    try:
        return engine.get_arrival_forecast(
            vehicle_type=vehicle_type, target_day=day, target_time=time
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/v1/dashboard/patterns")
def dashboard_patterns(vehicle_type: Literal["motor", "mobil"] = Query(default="motor")) -> dict:
    return engine.get_parking_patterns(vehicle_type=vehicle_type)


@app.post("/api/v1/auth/login")
def login(payload: LoginRequest) -> dict:
    user = storage.authenticate_user(payload.username, payload.password)
    if not user or user["role"] != "admin":
        raise HTTPException(
            status_code=401,
            detail="Username atau password yang dimasukkan tidak sesuai.",
        )
    return {
        "access_token": _sign_token(user),
        "user": {
            "id": user["id"],
            "username": user["username"],
            "fullName": user["fullName"],
            "role": user["role"],
        },
    }


@app.get("/api/v1/auth/me")
def auth_me(admin: dict = Depends(require_admin)) -> dict:
    return {
        "id": admin["id"],
        "username": admin["username"],
        "fullName": admin["fullName"],
        "role": admin["role"],
    }


@app.get("/api/v1/admin/monitoring")
def admin_monitoring(_admin: dict = Depends(require_admin)) -> dict:
    return engine.get_admin_monitoring()


@app.get("/api/v1/admin/reports/summary")
def admin_reports_summary(
    vehicle_type: Literal["all", "motor", "mobil"] = Query(default="all"),
    _admin: dict = Depends(require_admin),
) -> list[dict]:
    return engine.get_shift_reports(vehicle_type=vehicle_type)


@app.post("/api/v1/admin/calibrate")
def admin_calibrate(payload: CalibrateRequest, admin: dict = Depends(require_admin)) -> dict:
    engine.apply_calibration(
        vehicle_type=payload.vehicle_type,
        calibrated_occupancy=payload.calibrated_occupancy,
        reason=payload.reason.strip(),
        admin_name=f"{admin['fullName']} ({admin['username']})",
    )
    return {"status": "ok"}


@app.put("/api/v1/admin/config/{vehicle_type}")
def admin_update_config(
    vehicle_type: Literal["motor", "mobil"],
    payload: ConfigUpdateRequest,
    _admin: dict = Depends(require_admin),
) -> dict:
    if payload.critical_pct <= payload.warning_pct:
        raise HTTPException(status_code=400, detail="Ambang kritis harus lebih besar dari ambang waspada.")
    storage.update_config(
        vehicle_type=vehicle_type,
        capacity=payload.capacity,
        warning_pct=payload.warning_pct,
        critical_pct=payload.critical_pct,
    )
    return {"status": "ok"}


@app.get("/api/v1/sensors")
def admin_sensors_overview(_admin: dict = Depends(require_admin)) -> dict:
    return engine.get_public_sensors_overview()


@app.post("/api/v1/sensors")
def create_or_update_sensor(
    payload: SensorConfigCreateRequest,
    _admin: dict = Depends(require_admin),
) -> dict:
    clean_id = payload.device_id.strip()
    if not clean_id:
        raise HTTPException(status_code=400, detail="ID perangkat sensor wajib diisi.")
    return storage.upsert_sensor_config(
        device_id=clean_id,
        display_name=payload.display_name.strip(),
        vehicle_type=payload.vehicle_type,
        detection_mode=payload.detection_mode,
        mobil_threshold_ms=payload.mobil_threshold_ms,
        gate_in=payload.gate_in.strip(),
        gate_out=payload.gate_out.strip(),
        pin_in=payload.pin_in,
        pin_out=payload.pin_out,
        cooldown_ms=payload.cooldown_ms,
        enabled=payload.enabled,
    )


@app.put("/api/v1/sensors/{device_id}")
def update_sensor_settings(
    device_id: str,
    payload: SensorConfigUpdateRequest,
    _admin: dict = Depends(require_admin),
) -> dict:
    return storage.upsert_sensor_config(
        device_id=device_id.strip(),
        display_name=payload.display_name.strip(),
        vehicle_type=payload.vehicle_type,
        detection_mode=payload.detection_mode,
        mobil_threshold_ms=payload.mobil_threshold_ms,
        gate_in=payload.gate_in.strip(),
        gate_out=payload.gate_out.strip(),
        pin_in=payload.pin_in,
        pin_out=payload.pin_out,
        cooldown_ms=payload.cooldown_ms,
        enabled=payload.enabled,
    )


@app.delete("/api/v1/sensors/{device_id}")
def remove_sensor(
    device_id: str,
    _admin: dict = Depends(require_admin),
) -> dict:
    deleted = storage.delete_sensor_config(device_id.strip())
    if not deleted:
        raise HTTPException(status_code=404, detail="Perangkat sensor tidak ditemukan.")
    return {"status": "ok"}


@app.post("/api/v1/sensors/{device_id}/heartbeat")
def sensor_heartbeat(
    device_id: str,
    payload: SensorHeartbeatRequest | None = None,
    x_device_key: str | None = Header(default=None),
) -> dict:
    if DEVICE_API_KEY and x_device_key != DEVICE_API_KEY:
        raise HTTPException(status_code=401, detail="Device API key tidak valid.")
    cfg = storage.record_sensor_heartbeat(
        device_id=device_id.strip(),
        ip_address=payload.ip_address if payload else None,
        rssi=payload.rssi if payload else None,
        auto_create=True,
    )
    return {"status": "ok", "config": cfg}


@app.post("/api/v1/events")
def ingest_sensor_event(
    payload: SensorEventRequest,
    x_device_key: str | None = Header(default=None),
) -> dict:
    if DEVICE_API_KEY and x_device_key != DEVICE_API_KEY:
        raise HTTPException(status_code=401, detail="Device API key tidak valid.")
    cfg = storage.record_sensor_heartbeat(
        device_id=payload.device_id.strip(),
        auto_create=True,
        vehicle_type=payload.vehicle_type,
        gate_in=payload.gate,
    )
    if cfg and not cfg["enabled"]:
        return {"status": "ignored", "inserted": False, "reason": "sensor_disabled"}

    effective_vehicle_type = payload.vehicle_type
    if cfg:
        mode = cfg.get("detectionMode", "auto")
        if mode in ("motor", "mobil"):
            effective_vehicle_type = mode
        elif payload.duration_ms is not None:
            threshold = int(cfg.get("mobilThresholdMs", 600))
            effective_vehicle_type = "mobil" if payload.duration_ms >= threshold else "motor"

    inserted = storage.insert_event_idempotent(
        event_id=payload.event_id,
        device_id=payload.device_id.strip(),
        gate=payload.gate,
        vehicle_type=effective_vehicle_type,
        direction=payload.direction.upper(),
        count=payload.count,
        event_timestamp=payload.event_timestamp,
        source="ESP32",
        duration_ms=payload.duration_ms,
    )
    return {"status": "ok", "inserted": inserted, "vehicle_type": effective_vehicle_type}
