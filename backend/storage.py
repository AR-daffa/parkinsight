"""Penyimpanan SQLite untuk konfigurasi parkir, log kalibrasi, dan event sensor."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator

from .config import DB_PATH, DEFAULT_CAPACITIES, DEFAULT_THRESHOLDS, WIB_TZ


def _now_wib_label() -> str:
    return datetime.now(WIB_TZ).strftime("Hari ini, %H:%M WIB")


class ParkingStorage:
    """Mengelola persistensi SQLite agar kalibrasi, config, dan event tetap tersimpan."""

    def __init__(self, db_path=DB_PATH) -> None:
        self.db_path = db_path
        self._init_schema()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS parking_config (
                    vehicle_type TEXT PRIMARY KEY,
                    capacity INTEGER NOT NULL,
                    warning_pct INTEGER NOT NULL,
                    critical_pct INTEGER NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS calibration_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at_iso TEXT NOT NULL,
                    created_at_label TEXT NOT NULL,
                    vehicle_type TEXT NOT NULL,
                    previous_occupancy INTEGER NOT NULL,
                    calibrated_occupancy INTEGER NOT NULL,
                    offset_delta INTEGER NOT NULL,
                    target_date TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    admin_name TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ingested_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT UNIQUE NOT NULL,
                    device_id TEXT NOT NULL,
                    gate TEXT NOT NULL,
                    vehicle_type TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    count INTEGER NOT NULL,
                    event_timestamp TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    source TEXT NOT NULL
                );
                """
            )
            now_iso = datetime.now(WIB_TZ).isoformat()
            for vtype, cap in DEFAULT_CAPACITIES.items():
                conn.execute(
                    """
                    INSERT OR IGNORE INTO parking_config
                    (vehicle_type, capacity, warning_pct, critical_pct, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        vtype,
                        cap,
                        DEFAULT_THRESHOLDS["warningPct"],
                        DEFAULT_THRESHOLDS["criticalPct"],
                        now_iso,
                    ),
                )

    def get_configs(self) -> dict[str, dict[str, int]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM parking_config").fetchall()
        return {
            row["vehicle_type"]: {
                "capacity": int(row["capacity"]),
                "warningPct": int(row["warning_pct"]),
                "criticalPct": int(row["critical_pct"]),
            }
            for row in rows
        }

    def update_config(
        self, vehicle_type: str, capacity: int, warning_pct: int, critical_pct: int
    ) -> None:
        now_iso = datetime.now(WIB_TZ).isoformat()
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE parking_config
                SET capacity = ?, warning_pct = ?, critical_pct = ?, updated_at = ?
                WHERE vehicle_type = ?
                """,
                (capacity, warning_pct, critical_pct, now_iso, vehicle_type),
            )

    def add_calibration(
        self,
        vehicle_type: str,
        previous_occupancy: int,
        calibrated_occupancy: int,
        offset_delta: int,
        target_date: str,
        reason: str,
        admin_name: str = "Pengelola Triguna",
    ) -> None:
        now = datetime.now(WIB_TZ)
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO calibration_logs
                (created_at_iso, created_at_label, vehicle_type, previous_occupancy,
                 calibrated_occupancy, offset_delta, target_date, reason, admin_name)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now.isoformat(),
                    _now_wib_label(),
                    vehicle_type,
                    previous_occupancy,
                    calibrated_occupancy,
                    offset_delta,
                    target_date,
                    reason,
                    admin_name,
                ),
            )

    def get_calibrations(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM calibration_logs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [
            {
                "id": f"cal-{row['id']}",
                "createdAtLabel": row["created_at_label"],
                "vehicleType": row["vehicle_type"],
                "previousOccupancy": int(row["previous_occupancy"]),
                "calibratedOccupancy": int(row["calibrated_occupancy"]),
                "reason": row["reason"],
                "adminName": row["admin_name"],
            }
            for row in rows
        ]

    def get_calibration_offset_for_date(self, vehicle_type: str, target_date: str) -> int:
        with self._conn() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(SUM(offset_delta), 0) AS total_offset
                FROM calibration_logs
                WHERE vehicle_type = ? AND target_date = ?
                """,
                (vehicle_type, target_date),
            ).fetchone()
        return int(row["total_offset"]) if row else 0

    def insert_event_idempotent(
        self,
        event_id: str,
        device_id: str,
        gate: str,
        vehicle_type: str,
        direction: str,
        count: int,
        event_timestamp: str,
        source: str = "ESP32",
    ) -> bool:
        now_iso = datetime.now(WIB_TZ).isoformat()
        with self._conn() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO ingested_events
                (event_id, device_id, gate, vehicle_type, direction, count,
                 event_timestamp, received_at, source)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    device_id,
                    gate,
                    vehicle_type,
                    direction,
                    count,
                    event_timestamp,
                    now_iso,
                    source,
                ),
            )
            return cur.rowcount > 0

    def get_live_event_delta_for_date(self, vehicle_type: str, target_date: str) -> int:
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT direction, count
                FROM ingested_events
                WHERE vehicle_type = ? AND substr(event_timestamp, 1, 10) = ?
                """,
                (vehicle_type, target_date),
            ).fetchall()
        delta = 0
        for row in rows:
            c = int(row["count"])
            delta += c if row["direction"].upper() == "IN" else -c
        return delta

    def get_recent_ingested_events(self, limit: int = 12) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM ingested_events ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        out = []
        for row in rows:
            ts = datetime.fromisoformat(row["event_timestamp"])
            out.append(
                {
                    "id": row["event_id"],
                    "timestampLabel": ts.strftime("%H:%M:%S WIB"),
                    "gateName": row["gate"],
                    "vehicleType": row["vehicle_type"],
                    "direction": row["direction"].upper(),
                    "source": row["source"],
                }
            )
        return out
