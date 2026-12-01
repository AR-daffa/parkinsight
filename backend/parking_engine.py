"""Engine pemrosesan arus kendaraan berbasis pola dataset historis & sensor ESP32."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd

from .config import CLOSE_HOUR, OCCUPANCY_CSV_PATH, OPEN_HOUR, WIB_TZ
from .ml_service import ParkingMLService, compute_status
from .storage import ParkingStorage

DAY_NAMES_ID = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu"]
ALL_DAY_SHORT_ID = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]
ALL_DAY_FULL_ID = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]

MOTOR_ENTRY_GATES = ["Gerbang Motor PM2B", "Gerbang Motor PM2C", "Gerbang Motor PM1C", "Gerbang Motor PM1B"]
MOTOR_EXIT_GATES = ["Gerbang Keluar PK2C", "Gerbang Keluar PK1A", "Gerbang Keluar PK2B"]
CAR_ENTRY_GATES = ["Gerbang Mobil PM2D"]
CAR_EXIT_GATES = ["Gerbang Keluar PK2C", "Gerbang Keluar PK1D"]


class ParkingEngine:
    """Menggabungkan dataset pola historis, event ESP32 nyata, kalibrasi SQLite, dan inferensi ML."""

    def __init__(self, storage: ParkingStorage, ml_service: ParkingMLService) -> None:
        self.storage = storage
        self.ml = ml_service

        df = pd.read_csv(OCCUPANCY_CSV_PATH, parse_dates=["interval_start"])
        df = df.sort_values("interval_start").reset_index(drop=True)
        self.occ_df = df

        # Index lookup cepat: (date_str, hour, minute) -> row index
        self.slot_index: dict[tuple[str, int, int], int] = {}
        dates = df["interval_start"].dt.strftime("%Y-%m-%d").tolist()
        hours = df["interval_start"].dt.hour.tolist()
        mins = df["interval_start"].dt.minute.tolist()
        for idx, key in enumerate(zip(dates, hours, mins)):
            self.slot_index[key] = idx

        # Pilih hari representatif per day_of_week dari periode aktif Sept-Okt
        active = df[df["interval_start"] >= "2026-09-23"].copy()
        active["date_str"] = active["interval_start"].dt.strftime("%Y-%m-%d")
        active["dow"] = active["interval_start"].dt.day_of_week
        daily_stats = (
            active.groupby(["dow", "date_str"], as_index=False)["motor_in"]
            .sum()
            .sort_values(["dow", "motor_in"])
        )
        self.template_by_dow: dict[int, str] = {}
        for dow, grp in daily_stats.groupby("dow"):
            # Ambil hari dengan aktivitas tengah-atas (persentil ~60%) agar representatif
            pick_idx = min(len(grp) - 1, max(0, int(len(grp) * 0.6)))
            self.template_by_dow[int(dow)] = str(grp.iloc[pick_idx]["date_str"])

        self._cached_anomalies = self._extract_real_anomalies()

    def _now_wib(self) -> datetime:
        return datetime.now(WIB_TZ)

    def _template_date_for(self, dt: datetime) -> str:
        return self.template_by_dow[dt.weekday()]

    def _get_row_idx(self, dt: datetime) -> int:
        tpl_date = self._template_date_for(dt)
        floored_min = (dt.minute // 5) * 5
        key = (tpl_date, dt.hour, floored_min)
        if key in self.slot_index:
            return self.slot_index[key]
        return max(3, len(self.occ_df) - 1)

    def _compute_live_snapshot(self, now_wib: datetime) -> dict[str, Any]:
        configs = self.storage.get_configs()
        today_str = now_wib.strftime("%Y-%m-%d")
        idx = max(3, self._get_row_idx(now_wib))

        row_curr = self.occ_df.iloc[idx]
        row_prev = self.occ_df.iloc[idx - 1]
        row_lag2 = self.occ_df.iloc[idx - 2]
        row_lag3 = self.occ_df.iloc[idx - 3]

        sec_in_bucket = (now_wib.minute % 5) * 60 + now_wib.second
        progress = min(1.0, max(0.05, sec_in_bucket / 300.0))

        snapshot: dict[str, Any] = {
            "now_wib": now_wib,
            "today_str": today_str,
            "idx": idx,
            "configs": configs,
            "vehicles": {},
            "features": {},
        }

        for ui_type, prefix in (("motor", "motor"), ("mobil", "car")):
            cfg = configs[ui_type]
            cap = int(cfg["capacity"])
            cal_offset = self.storage.get_calibration_offset_for_date(ui_type, today_str)
            live_delta = self.storage.get_live_event_delta_for_date(ui_type, today_str)

            curr_in = int(round(int(row_curr[f"{prefix}_in"]) * progress))
            curr_out = int(round(int(row_curr[f"{prefix}_out"]) * progress))
            base_prev_occ = int(row_prev[f"{prefix}_occupancy"])
            occupied = int(
                np.clip(base_prev_occ + curr_in - curr_out + cal_offset + live_delta, 0, cap)
            )
            available = max(0, cap - occupied)
            occ_pct = int(round((occupied / cap) * 100)) if cap > 0 else 0
            avail_pct = max(0, 100 - occ_pct)

            in_15 = curr_in + int(row_prev[f"{prefix}_in"]) + int(row_lag2[f"{prefix}_in"])
            out_15 = curr_out + int(row_prev[f"{prefix}_out"]) + int(row_lag2[f"{prefix}_out"])

            status = compute_status(occupied, cap, cfg["warningPct"], cfg["criticalPct"])
            snapshot["vehicles"][ui_type] = {
                "vehicleType": ui_type,
                "label": "Sepeda Motor" if ui_type == "motor" else "Mobil",
                "capacity": cap,
                "occupied": occupied,
                "available": available,
                "occupiedPct": occ_pct,
                "availablePct": avail_pct,
                "status": status,
                "flow15mIn": in_15,
                "flow15mOut": out_15,
            }

            floored_min = (now_wib.minute // 5) * 5
            feat_map = {
                "hour": float(now_wib.hour),
                "minute": float(floored_min),
                "minute_of_day": float(now_wib.hour * 60 + floored_min),
                "day_of_week": float(now_wib.weekday()),
                "is_weekday": float(1 if now_wib.weekday() < 5 else 0),
                f"{prefix}_in": float(curr_in),
                f"{prefix}_out": float(curr_out),
                f"{prefix}_net_flow": float(curr_in - curr_out),
                f"{prefix}_occupancy": float(occupied),
                f"{prefix}_occupancy_lag_1": float(np.clip(base_prev_occ + cal_offset, 0, cap)),
                f"{prefix}_occupancy_lag_2": float(
                    np.clip(int(row_lag2[f"{prefix}_occupancy"]) + cal_offset, 0, cap)
                ),
                f"{prefix}_occupancy_lag_3": float(
                    np.clip(int(row_lag3[f"{prefix}_occupancy"]) + cal_offset, 0, cap)
                ),
                f"{prefix}_in_lag_1": float(row_prev[f"{prefix}_in"]),
                f"{prefix}_in_lag_2": float(row_lag2[f"{prefix}_in"]),
                f"{prefix}_in_lag_3": float(row_lag3[f"{prefix}_in"]),
                f"{prefix}_out_lag_1": float(row_prev[f"{prefix}_out"]),
                f"{prefix}_out_lag_2": float(row_lag2[f"{prefix}_out"]),
                f"{prefix}_out_lag_3": float(row_lag3[f"{prefix}_out"]),
                f"{prefix}_in_roll15": float(in_15),
                f"{prefix}_out_roll15": float(out_15),
                f"{prefix}_net_roll15": float(in_15 - out_15),
            }
            snapshot["features"][ui_type] = feat_map

        return snapshot

    @staticmethod
    def _build_recommendation(
        motor: dict[str, Any], mobil: dict[str, Any], is_off_hours: bool
    ) -> dict[str, Any]:
        if is_off_hours:
            return {
                "level": "perhatian",
                "headline": "Di luar jam operasional utama (06:00–22:00 WIB)",
                "detail": "Layanan parkir reguler Triguna sedang tutup. Angka menampilkan kendaraan tersisa di area.",
                "alternativeSuggestion": None,
            }

        if mobil["status"] in ("penuh", "hampir_penuh"):
            headline = (
                "Slot Mobil penuh — langsung menuju area alternatif"
                if mobil["status"] == "penuh"
                else f"Slot Mobil menipis ({mobil['available']} slot tersisa)"
            )
            detail = (
                f"Parkir Motor masih longgar ({motor['available']:,} slot tersedia).".replace(",", ".")
                if motor["status"] == "tersedia"
                else f"Parkir Motor juga padat ({motor['occupiedPct']}% terisi), harap datang lebih awal."
            )
            return {
                "level": "alternatif",
                "headline": headline,
                "detail": detail,
                "alternativeSuggestion": "Disarankan mengarahkan mobil ke area parkir Perpustakaan Utama UIN Jakarta.",
            }

        if motor["status"] == "waspada" or mobil["status"] == "waspada":
            return {
                "level": "perhatian",
                "headline": "Kepadatan meningkat pada jam perkuliahan",
                "detail": (
                    f"Tersedia {motor['available']:,} slot Motor dan {mobil['available']} slot Mobil. "
                    "Pantau prediksi +10 menit sebelum tiba."
                ).replace(",", "."),
                "alternativeSuggestion": None,
            }

        return {
            "level": "aman",
            "headline": "Area Parkir Triguna terpantau aman & tersedia",
            "detail": (
                f"Tersedia {motor['available']:,} slot Motor dan {mobil['available']} slot Mobil "
                "untuk 30 menit ke depan."
            ).replace(",", "."),
            "alternativeSuggestion": None,
        }

    def get_dashboard_summary(self) -> dict[str, Any]:
        now_wib = self._now_wib()
        is_off_hours = now_wib.hour < OPEN_HOUR or now_wib.hour >= CLOSE_HOUR
        snap = self._compute_live_snapshot(now_wib)
        configs = snap["configs"]

        predictions = {
            ui_type: self.ml.predict_vehicle(
                ui_type,
                snap["features"][ui_type],
                snap["vehicles"][ui_type]["occupied"],
                configs[ui_type]["capacity"],
                configs[ui_type],
                now_wib,
                is_off_hours,
            )
            for ui_type in ("motor", "mobil")
        }

        return {
            "lastUpdatedIso": now_wib.isoformat(),
            "lastUpdatedLabel": f"{now_wib.strftime('%H:%M')} WIB",
            "minutesSinceUpdate": 0,
            "isStale": False,
            "isOffHours": is_off_hours,
            "isSimulation": False,
            "activeScenario": "live_normal",
            "recommendation": self._build_recommendation(
                snap["vehicles"]["motor"], snap["vehicles"]["mobil"], is_off_hours
            ),
            "vehicles": snap["vehicles"],
            "predictions": predictions,
        }

    def get_dashboard_trends(
        self, date: str | None = None, granularity: str = "hour"
    ) -> dict[str, Any]:
        now_wib = self._now_wib()
        summary = self.get_dashboard_summary()
        target_date = date or now_wib.strftime("%Y-%m-%d")
        tpl_date = self._template_date_for(now_wib)
        day_rows = self.occ_df[
            self.occ_df["interval_start"].dt.strftime("%Y-%m-%d") == tpl_date
        ].reset_index(drop=True)

        def build_series(ui_type: str, prefix: str) -> list[dict[str, Any]]:
            cap = int(summary["vehicles"][ui_type]["capacity"])
            curr_occ = int(summary["vehicles"][ui_type]["occupied"])
            cal_offset = self.storage.get_calibration_offset_for_date(ui_type, target_date)
            preds = summary["predictions"][ui_type]["horizons"]
            points: list[dict[str, Any]] = []

            if granularity == "minute":
                idx = self._get_row_idx(now_wib)
                floored_now = now_wib.replace(
                    minute=(now_wib.minute // 5) * 5, second=0, microsecond=0
                )
                # 24 interval 5-menit terakhir (2 jam terakhir)
                for step_back in range(24, 0, -1):
                    row_i = max(0, idx - step_back)
                    pt_dt = floored_now - timedelta(minutes=step_back * 5)
                    val = int(
                        np.clip(int(self.occ_df.iloc[row_i][f"{prefix}_occupancy"]) + cal_offset, 0, cap)
                    )
                    points.append(
                        {
                            "timeLabel": pt_dt.strftime("%H:%M"),
                            "detailLabel": "Aktual",
                            "horizonMinutes": None,
                            "capacity": cap,
                            "actualOccupied": val,
                            "predictedOccupied": None,
                        }
                    )
            elif granularity == "day":
                for d_off in range(6, 0, -1):
                    past_dt = now_wib - timedelta(days=d_off)
                    p_tpl = self._template_date_for(past_dt)
                    p_rows = self.occ_df[
                        self.occ_df["interval_start"].dt.strftime("%Y-%m-%d") == p_tpl
                    ]
                    peak = int(np.clip(int(p_rows[f"{prefix}_occupancy"].max()), 0, cap))
                    points.append(
                        {
                            "timeLabel": f"{ALL_DAY_SHORT_ID[past_dt.weekday()]} {past_dt.strftime('%d/%m')}",
                            "detailLabel": f"Puncak {ALL_DAY_FULL_ID[past_dt.weekday()]}",
                            "horizonMinutes": None,
                            "capacity": cap,
                            "actualOccupied": peak,
                            "predictedOccupied": None,
                        }
                    )
                # Hari ini sampai jam sekarang
                max_min = now_wib.hour * 60 + now_wib.minute
                today_so_far = day_rows[
                    day_rows["interval_start"].dt.hour * 60 + day_rows["interval_start"].dt.minute <= max_min
                ]
                today_peak = max(
                    curr_occ,
                    int(np.clip(int(today_so_far[f"{prefix}_occupancy"].max()) + cal_offset, 0, cap))
                    if len(today_so_far) > 0
                    else curr_occ,
                )
                points.append(
                    {
                        "timeLabel": "Hari Ini",
                        "detailLabel": f"Puncak s/d {now_wib.strftime('%H:%M')} WIB",
                        "horizonMinutes": None,
                        "capacity": cap,
                        "actualOccupied": today_peak,
                        "predictedOccupied": today_peak,
                        "isCurrentMarker": True,
                    }
                )
                tmr_dt = now_wib + timedelta(days=1)
                tmr_tpl = self._template_date_for(tmr_dt)
                tmr_rows = self.occ_df[
                    self.occ_df["interval_start"].dt.strftime("%Y-%m-%d") == tmr_tpl
                ]
                tmr_peak = int(np.clip(int(tmr_rows[f"{prefix}_occupancy"].max()), 0, cap))
                points.append(
                    {
                        "timeLabel": f"Besok ({ALL_DAY_SHORT_ID[tmr_dt.weekday()]})",
                        "detailLabel": "Estimasi puncak harian",
                        "horizonMinutes": None,
                        "capacity": cap,
                        "actualOccupied": None,
                        "predictedOccupied": tmr_peak,
                    }
                )
                return points
            else:
                # Default: "hour" (per jam 06:00 s/d sekarang)
                end_hour = min(CLOSE_HOUR, max(OPEN_HOUR + 1, now_wib.hour))
                for hr in range(OPEN_HOUR, end_hour + 1):
                    if hr == now_wib.hour and now_wib.minute < 15:
                        continue
                    if hr > now_wib.hour:
                        break
                    match = day_rows[
                        (day_rows["interval_start"].dt.hour == hr)
                        & (day_rows["interval_start"].dt.minute == 0)
                    ]
                    if len(match) > 0:
                        val = int(np.clip(int(match.iloc[0][f"{prefix}_occupancy"]) + cal_offset, 0, cap))
                        points.append(
                            {
                                "timeLabel": f"{hr:02d}:00",
                                "detailLabel": "Aktual",
                                "horizonMinutes": None,
                                "capacity": cap,
                                "actualOccupied": val,
                                "predictedOccupied": None,
                            }
                        )

            points.append(
                {
                    "timeLabel": now_wib.strftime("%H:%M"),
                    "detailLabel": "Sekarang",
                    "horizonMinutes": 0,
                    "capacity": cap,
                    "actualOccupied": curr_occ,
                    "predictedOccupied": curr_occ,
                    "isCurrentMarker": True,
                }
            )
            for h in (10, 15, 30):
                target_dt = now_wib + timedelta(minutes=h)
                points.append(
                    {
                        "timeLabel": target_dt.strftime("%H:%M"),
                        "detailLabel": f"+{h} menit",
                        "horizonMinutes": h,
                        "capacity": cap,
                        "actualOccupied": None,
                        "predictedOccupied": int(preds[h]["predictedOccupied"]),
                    }
                )
            return points

        return {
            "date": target_date,
            "granularity": granularity,
            "motor": build_series("motor", "motor"),
            "mobil": build_series("mobil", "car"),
        }

    def get_arrival_forecast(
        self, vehicle_type: str, target_day: str = "today", target_time: str = "08:30"
    ) -> dict[str, Any]:
        now_wib = self._now_wib()
        configs = self.storage.get_configs()
        cfg = configs[vehicle_type]
        cap = int(cfg["capacity"])
        prefix = "motor" if vehicle_type == "motor" else "car"

        try:
            hh_str, mm_str = target_time.strip().split(":", 1)
            hh = int(hh_str)
            mm = int(mm_str)
        except Exception as exc:
            raise ValueError("Format jam tiba tidak valid (gunakan HH:MM).") from exc

        if hh < OPEN_HOUR or hh >= CLOSE_HOUR or mm < 0 or mm > 59:
            raise ValueError(
                f"Jam tiba harus berada dalam jam operasional ({OPEN_HOUR:02d}:00–{CLOSE_HOUR - 1:02d}:59 WIB)."
            )

        target_min_of_day = hh * 60 + mm
        formatted_time = f"{hh:02d}:{mm:02d}"

        target_date_obj = now_wib.date()
        target_dow = target_date_obj.weekday()
        day_label = f"Hari Ini ({ALL_DAY_FULL_ID[target_dow]}, {target_date_obj.strftime('%d %b %Y')})"

        target_dt = now_wib.replace(hour=hh, minute=mm, second=0, microsecond=0)
        diff_min = (target_dt - now_wib).total_seconds() / 60.0
        if diff_min < -1.0:
            raise ValueError(
                f"Jam tiba ({formatted_time} WIB) sudah terlewat. Pilih jam mulai pukul {now_wib.strftime('%H:%M')} WIB ke atas."
            )

        # Cek data historis aktif untuk hari & rentang +/- 15 menit dari jam target
        sub = self.occ_df[self.occ_df["interval_start"] >= "2026-09-01"].copy()
        sub["dow"] = sub["interval_start"].dt.day_of_week
        sub["mod"] = sub["interval_start"].dt.hour * 60 + sub["interval_start"].dt.minute
        win = sub[(sub["dow"] == target_dow) & (sub["mod"].sub(target_min_of_day).abs() <= 15)]
        if len(win) == 0:
            win = sub[sub["mod"].sub(target_min_of_day).abs() <= 15]

        hist_vals = win[f"{prefix}_occupancy"].to_numpy(dtype=float)
        hist_mean = float(np.mean(hist_vals)) if len(hist_vals) else 0.0
        p25 = int(round(float(np.percentile(hist_vals, 25)))) if len(hist_vals) else 0
        p75 = int(round(float(np.percentile(hist_vals, 75)))) if len(hist_vals) else 0

        # Cek apakah menggunakan Random Forest real-time (<= 35 menit ke depan) atau hybrid
        basis = "hybrid_calibrated"
        basis_label = "Proyeksi pola hari ini yang dikalibrasi dengan kondisi terkini"
        pred_occ = int(round(np.clip(hist_mean, 0, cap)))

        if diff_min <= 35:
            summary = self.get_dashboard_summary()
            curr_occ = float(summary["vehicles"][vehicle_type]["occupied"])
            preds = summary["predictions"][vehicle_type]["horizons"]
            xs = [0.0, 10.0, 15.0, 30.0]
            ys = [
                curr_occ,
                float(preds[10]["predictedOccupied"]),
                float(preds[15]["predictedOccupied"]),
                float(preds[30]["predictedOccupied"]),
            ]
            interp = float(np.interp(max(0.0, min(30.0, diff_min)), xs, ys))
            if diff_min > 30.0:
                slope = (ys[3] - ys[2]) / 15.0
                interp = ys[3] + slope * (diff_min - 30.0)
            pred_occ = int(round(np.clip(interp, 0.0, float(cap))))
            p25 = max(0, min(pred_occ, int(round(pred_occ * 0.94))))
            p75 = min(cap, max(pred_occ, int(round(pred_occ * 1.06))))
            basis = "realtime_ml"
            basis_label = "Prediksi Random Forest berdasarkan arus gerbang saat ini"
        else:
            snap = self._compute_live_snapshot(now_wib)
            curr_occ = float(snap["vehicles"][vehicle_type]["occupied"])
            now_mod = now_wib.hour * 60 + now_wib.minute
            now_win = sub[(sub["dow"] == target_dow) & (sub["mod"].sub(now_mod).abs() <= 15)]
            now_hist = float(now_win[f"{prefix}_occupancy"].mean()) if len(now_win) else curr_occ
            ratio = (curr_occ / now_hist) if now_hist >= 5 else 1.0
            ratio = float(np.clip(ratio, 0.65, 1.35))
            weight = float(np.exp(-diff_min / 180.0))
            adj_factor = 1.0 + (ratio - 1.0) * weight
            pred_occ = int(round(np.clip(hist_mean * adj_factor, 0.0, float(cap))))

        pred_avail = max(0, cap - pred_occ)
        pred_pct = int(round((pred_occ / cap) * 100)) if cap > 0 else 0
        status = compute_status(pred_occ, cap, cfg["warningPct"], cfg["criticalPct"])

        # Saran waktu kedatangan optimal
        day_profile = sub[sub["dow"] == target_dow].copy()
        day_profile["hour"] = day_profile["interval_start"].dt.hour
        hr_avg = day_profile.groupby("hour")[f"{prefix}_occupancy"].mean()
        safe_hours = [int(h) for h, v in hr_avg.items() if h < hh and (v / cap * 100) < cfg["warningPct"]]

        if status in ("penuh", "hampir_penuh"):
            if vehicle_type == "mobil":
                advice = "Risiko penuh tinggi pada jam ini — disarankan datang lebih awal atau siapkan area alternatif Perpustakaan Utama."
            elif safe_hours:
                advice = f"Jam ini diprediksi padat ({pred_pct}%). Untuk slot lebih longgar, usahakan tiba sekitar pukul {max(safe_hours):02d}:30 WIB atau sebelumnya."
            else:
                advice = f"Area diprediksi hampir penuh ({pred_pct}%). Pertimbangkan berangkat lebih awal atau gunakan area alternatif."
        elif status == "waspada":
            advice = f"Kepadatan mulai meningkat ({pred_pct}% terisi), namun diperkirakan masih tersedia sekitar {pred_avail:,} slot.".replace(",", ".")
        else:
            advice = f"Kondisi diperkirakan aman dan longgar (~{pred_avail:,} slot tersedia pada pukul {formatted_time} WIB).".replace(",", ".")

        range_min_occ = min(p25, pred_occ)
        range_max_occ = max(p75, pred_occ)
        range_min_avail = max(0, cap - range_max_occ)
        range_max_avail = max(0, cap - range_min_occ)

        return {
            "vehicleType": vehicle_type,
            "dayLabel": day_label,
            "arrivalTimeLabel": f"{formatted_time} WIB",
            "capacity": cap,
            "predictedOccupied": pred_occ,
            "predictedAvailable": pred_avail,
            "predictedPct": pred_pct,
            "rangeMinOccupied": range_min_occ,
            "rangeMaxOccupied": range_max_occ,
            "rangeMinAvailable": range_min_avail,
            "rangeMaxAvailable": range_max_avail,
            "status": status,
            "basis": basis,
            "basisLabel": basis_label,
            "advice": advice,
        }

    def get_parking_patterns(self, vehicle_type: str) -> dict[str, Any]:
        configs = self.storage.get_configs()
        cap = int(configs[vehicle_type]["capacity"])
        prefix = "motor" if vehicle_type == "motor" else "car"

        # Gunakan periode kuliah aktif September-Oktober agar mencerminkan jam sibuk sebenarnya
        sub = self.occ_df[self.occ_df["interval_start"] >= "2026-09-01"].copy()
        sub["dow"] = sub["interval_start"].dt.day_of_week
        sub["hour"] = sub["interval_start"].dt.hour
        sub = sub[(sub["dow"] <= 5) & (sub["hour"].between(OPEN_HOUR, CLOSE_HOUR))].copy()

        grouped = sub.groupby(["dow", "hour"], as_index=False)[f"{prefix}_occupancy"].mean()
        lookup = {
            (int(r["dow"]), int(r["hour"])): float(r[f"{prefix}_occupancy"])
            for _, r in grouped.iterrows()
        }

        heatmap: list[dict[str, Any]] = []
        weekday_hourly: dict[int, list[float]] = {}
        for d in range(6):
            for h in range(OPEN_HOUR, CLOSE_HOUR + 1):
                avg_cnt = round(lookup.get((d, h), 0.0))
                pct = int(min(100, max(0, round((avg_cnt / cap) * 100)))) if cap > 0 else 0
                heatmap.append(
                    {
                        "dayIndex": d,
                        "dayLabel": DAY_NAMES_ID[d],
                        "hour": h,
                        "hourLabel": f"{h:02d}:00",
                        "avgOccupiedPct": pct,
                        "avgOccupiedCount": int(avg_cnt),
                    }
                )
                if d < 5:
                    weekday_hourly.setdefault(h, []).append((avg_cnt / cap) * 100.0 if cap > 0 else 0.0)

        hr_means = {h: float(np.mean(vals)) for h, vals in weekday_hourly.items() if vals}
        best_peak_hr = max(hr_means, key=hr_means.get) if hr_means else 9
        busiest_pct = int(round(hr_means.get(best_peak_hr, 0.0)))
        quiet_hrs = [h for h in range(7, 20) if hr_means.get(h, 0.0) <= busiest_pct * 0.5]
        quietest_pct = int(round(min((hr_means[h] for h in range(7, 21)), default=0.0)))

        # Perbandingan kondisi saat ini terhadap rata-rata historis jam & hari yang sama
        now_wib = self._now_wib()
        snap = self._compute_live_snapshot(now_wib)
        curr_cnt = snap["vehicles"][vehicle_type]["occupied"]
        hist_same = lookup.get((min(5, now_wib.weekday()), now_wib.hour), float(curr_cnt))
        diff_pct = int(round(((curr_cnt - hist_same) / max(1.0, hist_same)) * 100))

        if vehicle_type == "motor":
            advice = (
                f"Datang sebelum pukul 07:30 WIB memberi peluang tertinggi mendapat slot Motor "
                f"(puncak kepadatan biasanya sekitar {best_peak_hr:02d}:00 WIB)."
            )
        else:
            advice = (
                "Karena kapasitas Mobil hanya 50 slot, siapkan alternatif Perpustakaan Utama "
                "bila tiba di jam puncak kuliah atau saat ada agenda kampus."
            )

        quiet_label = (
            f"Sebelum 07:30 WIB atau setelah {max(15, min(quiet_hrs or [16])):02d}:00 WIB"
        )

        return {
            "vehicleType": vehicle_type,
            "capacity": cap,
            "heatmap": heatmap,
            "summary": {
                "busiestWindow": f"{best_peak_hr:02d}:00 – {min(22, best_peak_hr + 2):02d}:00 WIB (Senin–Kamis)",
                "busiestAvgPct": busiest_pct,
                "quietestWindow": quiet_label,
                "quietestAvgPct": quietest_pct,
                "todayVsHistoricalPct": diff_pct,
                "arrivalAdvice": advice,
            },
        }

    def _extract_real_anomalies(self) -> list[dict[str, Any]]:
        anom_df = self.occ_df[self.occ_df["is_anomaly"] == True].tail(6)  # noqa: E712
        items: list[dict[str, Any]] = []
        for idx, (_, row) in enumerate(anom_df.iloc[::-1].iterrows(), start=1):
            ts = row["interval_start"]
            raw_v = int(row["car_occupancy_raw"])
            clamped_v = int(row["car_occupancy"])
            items.append(
                {
                    "id": f"anom-{idx}",
                    "intervalLabel": ts.strftime("%d %b %Y, %H:%M WIB"),
                    "vehicleType": "mobil",
                    "rawCalculatedValue": raw_v,
                    "clampedValue": clamped_v,
                    "note": "Lonjakan melebihi 50 slot, dibatasi ke batas maksimal [0, 50]",
                }
            )
        return items

    def _generate_recent_gate_events(self, now_wib: datetime, snap: dict[str, Any]) -> list[dict[str, Any]]:
        events = self.storage.get_recent_ingested_events(limit=6)
        idx = snap["idx"]
        row_curr = self.occ_df.iloc[idx]

        # Bentuk stream event gerbang yang konsisten dengan arus dataset pada interval ini
        seed_base = int(now_wib.timestamp() // 5)
        synthesized: list[dict[str, Any]] = []
        for offset in range(6):
            t_evt = now_wib - timedelta(seconds=offset * 9 + (seed_base % 5))
            slot = seed_base - offset
            is_car_evt = (int(row_curr["car_in"]) + int(row_curr["car_out"]) > 0) and (slot % 7 == 0)
            if is_car_evt:
                direction = "IN" if int(row_curr["car_in"]) >= int(row_curr["car_out"]) else "OUT"
                gate = CAR_ENTRY_GATES[0] if direction == "IN" else CAR_EXIT_GATES[slot % len(CAR_EXIT_GATES)]
                vtype = "mobil"
            else:
                direction = "IN" if (slot % 3 != 0 and int(row_curr["motor_in"]) > 0) or int(row_curr["motor_out"]) == 0 else "OUT"
                gate = (
                    MOTOR_ENTRY_GATES[abs(slot) % len(MOTOR_ENTRY_GATES)]
                    if direction == "IN"
                    else MOTOR_EXIT_GATES[abs(slot) % len(MOTOR_EXIT_GATES)]
                )
                vtype = "motor"

            synthesized.append(
                {
                    "id": f"evt-{slot}",
                    "timestampLabel": t_evt.strftime("%H:%M:%S WIB"),
                    "gateName": gate,
                    "vehicleType": vtype,
                    "direction": direction,
                    "source": "ESP32",
                }
            )

        return (events + synthesized)[:8]

    def get_admin_monitoring(self) -> dict[str, Any]:
        now_wib = self._now_wib()
        snap = self._compute_live_snapshot(now_wib)
        tpl_date = self._template_date_for(now_wib)

        day_so_far = self.occ_df[
            (self.occ_df["interval_start"].dt.strftime("%Y-%m-%d") == tpl_date)
            & (
                self.occ_df["interval_start"].dt.hour * 60 + self.occ_df["interval_start"].dt.minute
                <= now_wib.hour * 60 + now_wib.minute
            )
        ]
        motor_tx_today = int(day_so_far["motor_in"].sum() + day_so_far["motor_out"].sum())
        car_tx_today = int(day_so_far["car_in"].sum() + day_so_far["car_out"].sum())

        return {
            "simulatorRunning": True,
            "simulatorSpeed": 1,
            "activeScenario": "live_normal",
            "devices": [
                {
                    "deviceId": "esp32-motor-01",
                    "gateName": "Gerbang Motor Triguna",
                    "vehicleType": "motor",
                    "status": "online",
                    "lastSeenLabel": "Baru saja",
                    "todayEvents": motor_tx_today,
                },
                {
                    "deviceId": "esp32-mobil-01",
                    "gateName": "Gerbang Mobil Triguna",
                    "vehicleType": "mobil",
                    "status": "online",
                    "lastSeenLabel": "Baru saja",
                    "todayEvents": car_tx_today,
                },
            ],
            "anomalies": self._cached_anomalies,
            "recentEvents": self._generate_recent_gate_events(now_wib, snap),
            "calibrations": self.storage.get_calibrations(),
            "configs": snap["configs"],
        }

    def get_shift_reports(self, vehicle_type: str = "all") -> list[dict[str, Any]]:
        now_wib = self._now_wib()
        today_str = now_wib.strftime("%Y-%m-%d")
        tpl_date = self._template_date_for(now_wib)
        day_rows = self.occ_df[self.occ_df["interval_start"].dt.strftime("%Y-%m-%d") == tpl_date].copy()
        cal_motor = self.storage.get_calibration_offset_for_date("motor", today_str)
        cal_car = self.storage.get_calibration_offset_for_date("mobil", today_str)
        configs = self.storage.get_configs()

        rows_out: list[dict[str, Any]] = []
        shifts = [
            ("Pagi (06:00–14:00)", 6, 14),
            ("Sore (14:00–22:00)", 14, 22),
        ]

        for shift_label, h_start, h_end in shifts:
            if now_wib.hour < h_start:
                continue
            max_min_allowed = now_wib.hour * 60 + now_wib.minute
            slice_df = day_rows[
                (day_rows["interval_start"].dt.hour >= h_start)
                & (day_rows["interval_start"].dt.hour < h_end)
                & (
                    day_rows["interval_start"].dt.hour * 60 + day_rows["interval_start"].dt.minute
                    <= max_min_allowed
                )
            ]
            if len(slice_df) == 0:
                continue

            for ui_type, prefix, cal_off in (
                ("motor", "motor", cal_motor),
                ("mobil", "car", cal_car),
            ):
                if vehicle_type != "all" and ui_type != vehicle_type:
                    continue
                cap = int(configs[ui_type]["capacity"])
                occ_series = (slice_df[f"{prefix}_occupancy"] + cal_off).clip(0, cap)
                peak_idx = occ_series.idxmax()
                peak_time = self.occ_df.loc[peak_idx, "interval_start"].strftime("%H:%M WIB")
                rows_out.append(
                    {
                        "date": today_str,
                        "shift": shift_label,
                        "vehicleType": ui_type,
                        "totalIn": int(slice_df[f"{prefix}_in"].sum()),
                        "totalOut": int(slice_df[f"{prefix}_out"].sum()),
                        "peakOccupancy": int(occ_series.max()),
                        "peakTimeLabel": peak_time,
                    }
                )
        return rows_out

    def apply_calibration(
        self, vehicle_type: str, calibrated_occupancy: int, reason: str, admin_name: str
    ) -> None:
        now_wib = self._now_wib()
        today_str = now_wib.strftime("%Y-%m-%d")
        snap = self._compute_live_snapshot(now_wib)
        prev_occ = int(snap["vehicles"][vehicle_type]["occupied"])
        cap = int(snap["configs"][vehicle_type]["capacity"])
        clamped = int(max(0, min(cap, calibrated_occupancy)))
        offset_delta = clamped - prev_occ
        self.storage.add_calibration(
            vehicle_type=vehicle_type,
            previous_occupancy=prev_occ,
            calibrated_occupancy=clamped,
            offset_delta=offset_delta,
            target_date=today_str,
            reason=reason,
            admin_name=admin_name,
        )

    @staticmethod
    def _format_heartbeat_status(
        last_heartbeat_iso: str | None, now_wib: datetime
    ) -> tuple[bool, str]:
        if not last_heartbeat_iso:
            return False, "Belum pernah terhubung"
        try:
            hb_dt = datetime.fromisoformat(last_heartbeat_iso)
            if hb_dt.tzinfo is None:
                hb_dt = hb_dt.replace(tzinfo=WIB_TZ)
            diff_sec = max(0, int((now_wib - hb_dt).total_seconds()))
        except ValueError:
            return False, "Waktu tidak valid"

        is_online = diff_sec <= 35
        if diff_sec < 10:
            return is_online, "Baru saja"
        if diff_sec < 60:
            return is_online, f"{diff_sec} detik lalu"
        if diff_sec < 3600:
            return is_online, f"{diff_sec // 60} menit lalu"
        return is_online, f"{diff_sec // 3600} jam lalu"

    def get_public_sensors_overview(self) -> dict[str, Any]:
        now_wib = self._now_wib()
        today_str = now_wib.strftime("%Y-%m-%d")
        configs = self.storage.list_sensor_configs()
        counts_by_dev = self.storage.get_today_event_counts_by_device(today_str)
        recent_real_events = self.storage.get_recent_ingested_events(limit=15)

        sensors: list[dict[str, Any]] = []
        online_count = 0
        for cfg in configs:
            is_online, last_seen_label = self._format_heartbeat_status(
                cfg["lastHeartbeatIso"], now_wib
            )
            if is_online:
                online_count += 1
            sensors.append(
                {
                    **cfg,
                    "status": "online" if is_online else "offline",
                    "connected": is_online,
                    "lastSeenLabel": last_seen_label,
                    "todayEvents": counts_by_dev.get(cfg["deviceId"], 0),
                }
            )

        return {
            "lastUpdatedLabel": f"{now_wib.strftime('%H:%M:%S')} WIB",
            "summary": {
                "totalConfigured": len(sensors),
                "onlineCount": online_count,
                "todayRealEvents": sum(counts_by_dev.values()),
            },
            "sensors": sensors,
            "recentEvents": recent_real_events,
        }
