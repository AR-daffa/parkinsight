"""Penyimpanan PostgreSQL (Supabase) / SQLite untuk konfigurasi parkir, kalibrasi, dan event sensor."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover - opsional jika hanya memakai SQLite
    psycopg = None
    dict_row = None

from .config import (
    ADMIN_PASSWORD,
    ADMIN_USERNAME,
    DATABASE_URL,
    DB_PATH,
    DEFAULT_CAPACITIES,
    DEFAULT_THRESHOLDS,
    WIB_TZ,
)


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), 100_000
    )
    return f"pbkdf2_sha256$100000${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, iter_str, salt_hex, hash_hex = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iter_str),
        )
        return hmac.compare_digest(dk.hex(), hash_hex)
    except Exception:
        return False


def _now_wib_label() -> str:
    return datetime.now(WIB_TZ).strftime("Hari ini, %H:%M WIB")


class ParkingStorage:
    """Mengelola persistensi ke Supabase PostgreSQL (jika DATABASE_URL diset) atau SQLite lokal."""

    def __init__(self, db_path=DB_PATH, database_url: str | None = None) -> None:
        self.db_path = db_path
        raw_url = DATABASE_URL if database_url is None else database_url
        raw_url = raw_url.strip()
        if raw_url.startswith("postgres://"):
            raw_url = "postgresql://" + raw_url.removeprefix("postgres://")
        self.database_url = raw_url
        self.is_postgres = self.database_url.startswith("postgresql://")
        if self.is_postgres and psycopg is None:
            print("[STORAGE] Package 'psycopg' belum terpasang, fallback ke SQLite lokal.")
            self.is_postgres = False

        if self.is_postgres:
            try:
                self._init_schema()
            except Exception as exc:
                print(
                    f"[STORAGE] Koneksi Supabase gagal ({exc}), fallback otomatis ke SQLite lokal."
                )
                self.is_postgres = False
                self._init_schema()
        else:
            self._init_schema()

    @contextmanager
    def _conn(self) -> Iterator[Any]:
        if self.is_postgres:
            assert psycopg is not None and dict_row is not None
            conn = psycopg.connect(
                self.database_url,
                row_factory=dict_row,
                prepare_threshold=None,
                connect_timeout=5,
            )
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
        else:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            try:
                yield conn
                conn.commit()
            finally:
                conn.close()

    def _exec(self, conn: Any, sql: str, params: tuple[Any, ...] = ()) -> Any:
        if self.is_postgres:
            return conn.execute(sql.replace("?", "%s"), params)
        return conn.execute(sql, params)

    def _init_schema(self) -> None:
        id_col = (
            "SERIAL PRIMARY KEY"
            if self.is_postgres
            else "INTEGER PRIMARY KEY AUTOINCREMENT"
        )
        statements = [
            """
            CREATE TABLE IF NOT EXISTS parking_config (
                vehicle_type TEXT PRIMARY KEY,
                capacity INTEGER NOT NULL,
                warning_pct INTEGER NOT NULL,
                critical_pct INTEGER NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS calibration_logs (
                id {id_col},
                created_at_iso TEXT NOT NULL,
                created_at_label TEXT NOT NULL,
                vehicle_type TEXT NOT NULL,
                previous_occupancy INTEGER NOT NULL,
                calibrated_occupancy INTEGER NOT NULL,
                offset_delta INTEGER NOT NULL,
                target_date TEXT NOT NULL,
                reason TEXT NOT NULL,
                admin_name TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS ingested_events (
                id {id_col},
                event_id TEXT UNIQUE NOT NULL,
                device_id TEXT NOT NULL,
                gate TEXT NOT NULL,
                vehicle_type TEXT NOT NULL,
                direction TEXT NOT NULL,
                count INTEGER NOT NULL,
                duration_ms INTEGER,
                event_timestamp TEXT NOT NULL,
                received_at TEXT NOT NULL,
                source TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS sensor_configs (
                device_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                vehicle_type TEXT NOT NULL,
                detection_mode TEXT NOT NULL DEFAULT 'auto',
                mobil_threshold_ms INTEGER NOT NULL DEFAULT 600,
                gate_in TEXT NOT NULL,
                gate_out TEXT NOT NULL,
                pin_in INTEGER NOT NULL,
                pin_out INTEGER NOT NULL,
                cooldown_ms INTEGER NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                last_heartbeat_iso TEXT,
                last_ip TEXT,
                last_rssi INTEGER,
                updated_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS users (
                id {id_col},
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                full_name TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'admin',
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
        ]

        with self._conn() as conn:
            for stmt in statements:
                conn.execute(stmt)

            self._ensure_column(conn, "ingested_events", "duration_ms", "INTEGER")
            self._ensure_column(
                conn, "sensor_configs", "detection_mode", "TEXT NOT NULL DEFAULT 'auto'"
            )
            self._ensure_column(
                conn,
                "sensor_configs",
                "mobil_threshold_ms",
                "INTEGER NOT NULL DEFAULT 600",
            )

            now_iso = datetime.now(WIB_TZ).isoformat()
            for vtype, cap in DEFAULT_CAPACITIES.items():
                self._exec(
                    conn,
                    """
                    INSERT INTO parking_config
                    (vehicle_type, capacity, warning_pct, critical_pct, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT (vehicle_type) DO NOTHING
                    """,
                    (
                        vtype,
                        cap,
                        DEFAULT_THRESHOLDS["warningPct"],
                        DEFAULT_THRESHOLDS["criticalPct"],
                        now_iso,
                    ),
                )

            sensor_count_row = self._exec(
                conn, "SELECT COUNT(*) AS cnt FROM sensor_configs"
            ).fetchone()
            if sensor_count_row and int(sensor_count_row["cnt"]) == 0:
                self._exec(
                    conn,
                    """
                    INSERT INTO sensor_configs
                    (device_id, display_name, vehicle_type, detection_mode,
                     mobil_threshold_ms, gate_in, gate_out, pin_in, pin_out,
                     cooldown_ms, enabled, last_heartbeat_iso, last_ip, last_rssi,
                     updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, NULL, ?)
                    ON CONFLICT (device_id) DO NOTHING
                    """,
                    (
                        "esp32-motor-01",
                        "ESP32 Demo (Sensor A=Masuk, B=Keluar)",
                        "motor",
                        "auto",
                        600,
                        "Gerbang Masuk (Sensor A)",
                        "Gerbang Keluar (Sensor B)",
                        18,
                        19,
                        1500,
                        1,
                        now_iso,
                    ),
                )

            user_count_row = self._exec(
                conn, "SELECT COUNT(*) AS cnt FROM users"
            ).fetchone()
            if user_count_row and int(user_count_row["cnt"]) == 0:
                self._exec(
                    conn,
                    """
                    INSERT INTO users
                    (username, password_hash, full_name, role, is_active, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (username) DO NOTHING
                    """,
                    (
                        ADMIN_USERNAME.strip(),
                        hash_password(ADMIN_PASSWORD),
                        "Administrator ParkInsight",
                        "admin",
                        1,
                        now_iso,
                        now_iso,
                    ),
                )

    def _ensure_column(
        self, conn: Any, table: str, column: str, definition: str
    ) -> None:
        if self.is_postgres:
            conn.execute(
                f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {definition}"
            )
            return
        cols = {
            row["name"]
            for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
        }
        if column not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def get_configs(self) -> dict[str, dict[str, int]]:
        with self._conn() as conn:
            rows = self._exec(conn, "SELECT * FROM parking_config").fetchall()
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
            self._exec(
                conn,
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
            self._exec(
                conn,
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
            rows = self._exec(
                conn,
                "SELECT * FROM calibration_logs ORDER BY id DESC LIMIT ?",
                (limit,),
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
            row = self._exec(
                conn,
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
        duration_ms: int | None = None,
    ) -> bool:
        now_iso = datetime.now(WIB_TZ).isoformat()
        with self._conn() as conn:
            cur = self._exec(
                conn,
                """
                INSERT INTO ingested_events
                (event_id, device_id, gate, vehicle_type, direction, count,
                 duration_ms, event_timestamp, received_at, source)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (event_id) DO NOTHING
                """,
                (
                    event_id,
                    device_id,
                    gate,
                    vehicle_type,
                    direction,
                    count,
                    duration_ms,
                    event_timestamp,
                    now_iso,
                    source,
                ),
            )
            return cur.rowcount > 0

    def get_live_event_delta_for_date(self, vehicle_type: str, target_date: str) -> int:
        with self._conn() as conn:
            rows = self._exec(
                conn,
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
            rows = self._exec(
                conn,
                "SELECT * FROM ingested_events ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        out = []
        for row in rows:
            try:
                ts = datetime.fromisoformat(row["event_timestamp"])
                ts_label = ts.strftime("%H:%M:%S WIB")
            except ValueError:
                ts_label = str(row["event_timestamp"])[:19]
            out.append(
                {
                    "id": row["event_id"],
                    "deviceId": row["device_id"],
                    "timestampLabel": ts_label,
                    "gateName": row["gate"],
                    "vehicleType": row["vehicle_type"],
                    "direction": row["direction"].upper(),
                    "count": int(row["count"]),
                    "durationMs": int(row["duration_ms"])
                    if row["duration_ms"] is not None
                    else None,
                    "source": row["source"],
                }
            )
        return out

    @staticmethod
    def _row_to_sensor_dict(row: Any) -> dict[str, Any]:
        return {
            "deviceId": row["device_id"],
            "displayName": row["display_name"],
            "vehicleType": row["vehicle_type"],
            "detectionMode": row["detection_mode"],
            "mobilThresholdMs": int(row["mobil_threshold_ms"]),
            "gateIn": row["gate_in"],
            "gateOut": row["gate_out"],
            "pinIn": int(row["pin_in"]),
            "pinOut": int(row["pin_out"]),
            "cooldownMs": int(row["cooldown_ms"]),
            "enabled": bool(int(row["enabled"])),
            "lastHeartbeatIso": row["last_heartbeat_iso"],
            "ipAddress": row["last_ip"],
            "rssi": int(row["last_rssi"]) if row["last_rssi"] is not None else None,
            "updatedAt": row["updated_at"],
        }

    def list_sensor_configs(self) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = self._exec(
                conn, "SELECT * FROM sensor_configs ORDER BY device_id ASC"
            ).fetchall()
        return [self._row_to_sensor_dict(row) for row in rows]

    def get_sensor_config(self, device_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = self._exec(
                conn,
                "SELECT * FROM sensor_configs WHERE device_id = ?",
                (device_id,),
            ).fetchone()
        return self._row_to_sensor_dict(row) if row else None

    def upsert_sensor_config(
        self,
        device_id: str,
        display_name: str,
        vehicle_type: str,
        gate_in: str,
        gate_out: str,
        pin_in: int,
        pin_out: int,
        cooldown_ms: int,
        enabled: bool,
        detection_mode: str = "auto",
        mobil_threshold_ms: int = 600,
    ) -> dict[str, Any]:
        now_iso = datetime.now(WIB_TZ).isoformat()
        with self._conn() as conn:
            self._exec(
                conn,
                """
                INSERT INTO sensor_configs
                (device_id, display_name, vehicle_type, detection_mode,
                 mobil_threshold_ms, gate_in, gate_out, pin_in, pin_out,
                 cooldown_ms, enabled, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(device_id) DO UPDATE SET
                    display_name = excluded.display_name,
                    vehicle_type = excluded.vehicle_type,
                    detection_mode = excluded.detection_mode,
                    mobil_threshold_ms = excluded.mobil_threshold_ms,
                    gate_in = excluded.gate_in,
                    gate_out = excluded.gate_out,
                    pin_in = excluded.pin_in,
                    pin_out = excluded.pin_out,
                    cooldown_ms = excluded.cooldown_ms,
                    enabled = excluded.enabled,
                    updated_at = excluded.updated_at
                """,
                (
                    device_id,
                    display_name,
                    vehicle_type,
                    detection_mode,
                    mobil_threshold_ms,
                    gate_in,
                    gate_out,
                    pin_in,
                    pin_out,
                    cooldown_ms,
                    1 if enabled else 0,
                    now_iso,
                ),
            )
            row = self._exec(
                conn,
                "SELECT * FROM sensor_configs WHERE device_id = ?",
                (device_id,),
            ).fetchone()
        return self._row_to_sensor_dict(row)

    def delete_sensor_config(self, device_id: str) -> bool:
        with self._conn() as conn:
            cur = self._exec(
                conn,
                "DELETE FROM sensor_configs WHERE device_id = ?",
                (device_id,),
            )
            return cur.rowcount > 0

    def record_sensor_heartbeat(
        self,
        device_id: str,
        ip_address: str | None = None,
        rssi: int | None = None,
        auto_create: bool = True,
        vehicle_type: str = "motor",
        gate_in: str = "Gerbang Masuk (Sensor A)",
        gate_out: str = "Gerbang Keluar (Sensor B)",
    ) -> dict[str, Any] | None:
        now_iso = datetime.now(WIB_TZ).isoformat()
        with self._conn() as conn:
            existing = self._exec(
                conn,
                "SELECT * FROM sensor_configs WHERE device_id = ?",
                (device_id,),
            ).fetchone()
            if existing is None:
                if not auto_create:
                    return None
                self._exec(
                    conn,
                    """
                    INSERT INTO sensor_configs
                    (device_id, display_name, vehicle_type, detection_mode,
                     mobil_threshold_ms, gate_in, gate_out, pin_in, pin_out,
                     cooldown_ms, enabled, last_heartbeat_iso, last_ip, last_rssi,
                     updated_at)
                    VALUES (?, ?, ?, 'auto', 600, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)
                    ON CONFLICT (device_id) DO NOTHING
                    """,
                    (
                        device_id,
                        device_id,
                        vehicle_type,
                        gate_in,
                        gate_out,
                        18,
                        19,
                        1500,
                        now_iso,
                        ip_address,
                        rssi,
                        now_iso,
                    ),
                )
            else:
                self._exec(
                    conn,
                    """
                    UPDATE sensor_configs
                    SET last_heartbeat_iso = ?,
                        last_ip = COALESCE(?, last_ip),
                        last_rssi = COALESCE(?, last_rssi)
                    WHERE device_id = ?
                    """,
                    (now_iso, ip_address, rssi, device_id),
                )
            row = self._exec(
                conn,
                "SELECT * FROM sensor_configs WHERE device_id = ?",
                (device_id,),
            ).fetchone()
        return self._row_to_sensor_dict(row) if row else None

    def get_today_event_counts_by_device(self, target_date: str) -> dict[str, int]:
        with self._conn() as conn:
            rows = self._exec(
                conn,
                """
                SELECT device_id, COALESCE(SUM(count), 0) AS total_events
                FROM ingested_events
                WHERE substr(event_timestamp, 1, 10) = ?
                GROUP BY device_id
                """,
                (target_date,),
            ).fetchall()
        return {str(row["device_id"]): int(row["total_events"]) for row in rows}

    @staticmethod
    def _row_to_user_dict(row: Any) -> dict[str, Any]:
        return {
            "id": int(row["id"]),
            "username": str(row["username"]),
            "fullName": str(row["full_name"]),
            "role": str(row["role"]),
            "isActive": bool(int(row["is_active"])),
            "createdAt": str(row["created_at"]),
            "updatedAt": str(row["updated_at"]),
        }

    def get_user_by_username(self, username: str) -> dict[str, Any] | None:
        clean_username = username.strip()
        if not clean_username:
            return None
        with self._conn() as conn:
            row = self._exec(
                conn,
                "SELECT * FROM users WHERE username = ?",
                (clean_username,),
            ).fetchone()
        return self._row_to_user_dict(row) if row else None

    def authenticate_user(self, username: str, password: str) -> dict[str, Any] | None:
        clean_username = username.strip()
        if not clean_username or not password:
            return None
        with self._conn() as conn:
            row = self._exec(
                conn,
                "SELECT * FROM users WHERE username = ?",
                (clean_username,),
            ).fetchone()
        if not row or not bool(int(row["is_active"])):
            return None
        if not verify_password(password, str(row["password_hash"])):
            return None
        return self._row_to_user_dict(row)

    def create_user(
        self,
        username: str,
        password: str,
        full_name: str,
        role: str = "admin",
        is_active: bool = True,
    ) -> dict[str, Any]:
        now_iso = datetime.now(WIB_TZ).isoformat()
        clean_username = username.strip()
        with self._conn() as conn:
            self._exec(
                conn,
                """
                INSERT INTO users
                (username, password_hash, full_name, role, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_username,
                    hash_password(password),
                    full_name.strip(),
                    role,
                    1 if is_active else 0,
                    now_iso,
                    now_iso,
                ),
            )
            row = self._exec(
                conn,
                "SELECT * FROM users WHERE username = ?",
                (clean_username,),
            ).fetchone()
        return self._row_to_user_dict(row)
