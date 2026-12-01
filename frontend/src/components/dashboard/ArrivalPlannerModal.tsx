"use client";

import { CalendarClock, Search, X } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { StatusBadge } from "@/components/ui/Badge";
import { useArrivalForecast } from "@/lib/hooks";
import type { VehicleType } from "@/lib/types";
import { cn, formatNumberID } from "@/lib/utils";

function getTimeBoundsWIB(): {
  minTime: string;
  defaultTime: string;
  isClosedToday: boolean;
} {
  const nowStr = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Jakarta",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date());
  const [hhStr, mmStr] = nowStr.split(":");
  const nowMin = Number(hhStr) * 60 + Number(mmStr);

  if (nowMin >= 21 * 60 + 55) {
    return { minTime: "21:55", defaultTime: "21:55", isClosedToday: true };
  }

  const minMin = Math.max(6 * 60, nowMin);
  const defMin = Math.min(21 * 60 + 55, minMin + 15);
  const fmt = (total: number) =>
    `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;

  return {
    minTime: fmt(minMin),
    defaultTime: fmt(defMin),
    isClosedToday: false,
  };
}

interface ArrivalPlannerModalProps {
  open: boolean;
  onClose: () => void;
}

function ArrivalPlannerDialog({ onClose }: { onClose: () => void }) {
  const [initialBounds] = useState(() => getTimeBoundsWIB());
  const [vehicleType, setVehicleType] = useState<VehicleType>("motor");
  const [minTime, setMinTime] = useState<string>(initialBounds.minTime);
  const [isClosedToday, setIsClosedToday] = useState<boolean>(
    initialBounds.isClosedToday,
  );
  const [time, setTime] = useState<string>(initialBounds.defaultTime);
  const [validationError, setValidationError] = useState<string | null>(null);

  const [submittedQuery, setSubmittedQuery] = useState<{
    vehicleType: VehicleType;
    time: string;
  } | null>(null);

  const forecastQuery = useArrivalForecast(
    submittedQuery?.vehicleType ?? vehicleType,
    "today",
    submittedQuery?.time ?? time,
    submittedQuery !== null,
  );
  const data = forecastQuery.data;

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  const isDirty =
    submittedQuery !== null &&
    (submittedQuery.vehicleType !== vehicleType || submittedQuery.time !== time);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    setValidationError(null);

    const bounds = getTimeBoundsWIB();
    setMinTime(bounds.minTime);
    setIsClosedToday(bounds.isClosedToday);

    if (bounds.isClosedToday) {
      setValidationError(
        "Jam operasional parkir hari ini (06:00–22:00 WIB) sudah berakhir.",
      );
      return;
    }

    if (!time || time < bounds.minTime || time > "21:55") {
      setValidationError(
        `Pilih jam antara ${bounds.minTime} – 21:55 WIB.`,
      );
      return;
    }

    setSubmittedQuery({ vehicleType, time });
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="arrival-planner-title"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-5 shadow-xl sm:p-6"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3">
          <h2
            id="arrival-planner-title"
            className="flex items-center gap-2 text-base font-bold text-slate-900"
          >
            <CalendarClock className="h-4 w-4 text-blue-600" />
            <span>Cek Rencana Kedatangan</span>
          </h2>

          <button
            type="button"
            onClick={onClose}
            aria-label="Tutup pop-up rencana kedatangan"
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-4 space-y-4">
          <div>
            <span className="block text-[11px] font-semibold text-slate-600">
              Jenis Kendaraan
            </span>
            <div className="mt-1.5 grid grid-cols-2 gap-2 rounded-xl bg-slate-100 p-1">
              <button
                type="button"
                onClick={() => setVehicleType("motor")}
                className={cn(
                  "rounded-lg px-3 py-2 text-xs font-semibold transition-all",
                  vehicleType === "motor"
                    ? "bg-emerald-600 text-white shadow-xs"
                    : "text-slate-600 hover:bg-white/60 hover:text-slate-900",
                )}
              >
                Sepeda Motor
              </button>
              <button
                type="button"
                onClick={() => setVehicleType("mobil")}
                className={cn(
                  "rounded-lg px-3 py-2 text-xs font-semibold transition-all",
                  vehicleType === "mobil"
                    ? "bg-blue-600 text-white shadow-xs"
                    : "text-slate-600 hover:bg-white/60 hover:text-slate-900",
                )}
              >
                Mobil
              </button>
            </div>
          </div>

          <div>
            <label
              htmlFor="modal-planner-time"
              className="block text-[11px] font-semibold text-slate-600"
            >
              Jam Tiba ({minTime} – 21:55 WIB)
            </label>
            <input
              id="modal-planner-time"
              type="time"
              min={minTime}
              max="21:55"
              step="60"
              value={time}
              disabled={isClosedToday}
              onChange={(e) => {
                setTime(e.target.value);
                setValidationError(null);
              }}
              required
              className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm font-medium text-slate-900 tabular-nums outline-none focus:border-blue-500 disabled:bg-slate-50 disabled:text-slate-400"
            />
          </div>

          {(validationError || forecastQuery.isError) && (
            <p className="rounded-xl bg-rose-50 px-3 py-2 text-xs font-medium text-rose-700">
              {validationError ??
                (forecastQuery.error instanceof Error
                  ? forecastQuery.error.message
                  : "Gagal memuat perkiraan slot.")}
            </p>
          )}

          <button
            type="submit"
            disabled={isClosedToday || forecastQuery.isFetching}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-xs font-semibold text-white shadow-xs transition-colors hover:bg-blue-700 disabled:opacity-60"
          >
            <Search className="h-3.5 w-3.5" />
            <span>
              {forecastQuery.isFetching
                ? "Menghitung..."
                : isDirty
                  ? "Perbarui Perkiraan"
                  : "Lihat Perkiraan Slot"}
            </span>
          </button>
        </form>

        {submittedQuery !== null && !validationError && !forecastQuery.isError && (
          <div
            className={cn(
              "mt-4 rounded-xl border border-slate-200/80 bg-slate-50/80 p-4 transition-opacity",
              isDirty && "opacity-65",
            )}
          >
            {data ? (
              <div className="space-y-2 tabular-nums">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs font-semibold text-slate-700">
                    {data.arrivalTimeLabel}
                  </p>
                  <StatusBadge status={data.status} />
                </div>

                <div>
                  <span className="text-2xl font-bold text-slate-900">
                    ~{formatNumberID(data.predictedAvailable)}
                  </span>
                  <span className="ml-1.5 text-xs text-slate-500">
                    / {formatNumberID(data.capacity)} slot tersedia
                  </span>
                </div>

                <p className="text-[11px] text-slate-500">
                  Rentang tipikal: {formatNumberID(data.rangeMinAvailable)} –{" "}
                  {formatNumberID(data.rangeMaxAvailable)} slot
                </p>
              </div>
            ) : (
              <p className="text-xs text-slate-500">
                Menghitung perkiraan slot...
              </p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export function ArrivalPlannerModal({
  open,
  onClose,
}: ArrivalPlannerModalProps) {
  if (!open) return null;
  return <ArrivalPlannerDialog onClose={onClose} />;
}
