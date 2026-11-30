"use client";

import { useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Card } from "@/components/ui/Card";
import type {
  DashboardTrendsResponse,
  TrendGranularity,
  TrendPoint,
  VehicleType,
} from "@/lib/types";
import { cn, formatNumberID } from "@/lib/utils";

const GRANULARITY_OPTIONS: Array<{
  value: TrendGranularity;
  label: string;
  subtitle: string;
}> = [
  {
    value: "minute",
    label: "Per Menit",
    subtitle: "Detail interval 5 menit (2 jam terakhir & proyeksi +10/+15/+30 menit).",
  },
  {
    value: "hour",
    label: "Per Jam",
    subtitle: "Pergerakan jumlah kendaraan per jam sejak pukul 06:00 WIB.",
  },
  {
    value: "day",
    label: "Per Hari",
    subtitle: "Ringkasan puncak okupansi 7 hari terakhir dan estimasi besok.",
  },
];

interface TooltipPayloadEntry {
  dataKey?: string;
  value?: number | null;
  payload?: TrendPoint;
}

function TrendCustomTooltip({
  active,
  payload,
  colorHex,
  granularity,
}: {
  active?: boolean;
  payload?: ReadonlyArray<TooltipPayloadEntry>;
  colorHex: string;
  granularity: TrendGranularity;
}) {
  if (!active || !payload || payload.length === 0) {
    return null;
  }

  const point = payload[0]?.payload;
  if (!point) return null;

  const suffix = granularity === "day" ? "" : " WIB";
  const headerDetail = point.detailLabel ? ` (${point.detailLabel})` : "";

  return (
    <div className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs shadow-md">
      <p className="font-semibold text-slate-900 tabular-nums">
        {point.timeLabel}
        {suffix}
        {headerDetail && (
          <span className="ml-1 font-medium text-blue-700">{headerDetail}</span>
        )}
      </p>

      <div className="mt-1.5 space-y-0.5 tabular-nums">
        {point.actualOccupied !== null && (
          <p className="flex items-center justify-between gap-4 text-slate-700">
            <span className="inline-flex items-center gap-1.5">
              <span
                className="inline-block h-2 w-2 rounded-full"
                style={{ backgroundColor: colorHex }}
              />
              Aktual
            </span>
            <span className="font-semibold text-slate-900">
              {formatNumberID(point.actualOccupied)} kendaraan
            </span>
          </p>
        )}

        {point.predictedOccupied !== null && !point.isCurrentMarker && (
          <p className="flex items-center justify-between gap-4 text-slate-700">
            <span className="inline-flex items-center gap-1.5">
              <span
                className="inline-block h-2 w-2 rounded-full border border-dashed bg-white"
                style={{ borderColor: colorHex }}
              />
              Prediksi
            </span>
            <span className="font-semibold text-slate-900">
              {formatNumberID(point.predictedOccupied)} kendaraan
            </span>
          </p>
        )}

        <p className="pt-0.5 text-[11px] text-slate-500">
          Sisa:{" "}
          {formatNumberID(
            Math.max(
              0,
              point.capacity -
                (point.predictedOccupied ?? point.actualOccupied ?? 0),
            ),
          )}{" "}
          dari {formatNumberID(point.capacity)} slot
        </p>
      </div>
    </div>
  );
}

interface SingleVehicleChartProps {
  title: string;
  colorHex: string;
  points: TrendPoint[];
  granularity: TrendGranularity;
}

function SingleVehicleChart({
  title,
  colorHex,
  points,
  granularity,
}: SingleVehicleChartProps) {
  const capacity = points[0]?.capacity ?? 0;

  return (
    <div>
      <div className="mb-3 flex items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-slate-800">{title}</h3>
        <div className="flex items-center gap-4 text-[11px] text-slate-500">
          <span className="inline-flex items-center gap-1.5">
            <svg width="20" height="6" aria-hidden="true">
              <line
                x1="0"
                y1="3"
                x2="20"
                y2="3"
                stroke={colorHex}
                strokeWidth="2.5"
              />
            </svg>
            Aktual
          </span>
          <span className="inline-flex items-center gap-1.5">
            <svg width="22" height="6" aria-hidden="true">
              <line
                x1="0"
                y1="3"
                x2="22"
                y2="3"
                stroke={colorHex}
                strokeWidth="2.5"
                strokeDasharray="4 3"
              />
            </svg>
            Prediksi
          </span>
        </div>
      </div>

      <div className="h-56 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart
            data={points}
            margin={{ top: 8, right: 12, left: -16, bottom: 0 }}
          >
            <CartesianGrid vertical={false} stroke="#f1f5f9" />
            <XAxis
              dataKey="timeLabel"
              interval={granularity === "minute" ? 3 : "preserveStartEnd"}
              tick={{ fontSize: 11, fill: "#64748b" }}
              axisLine={false}
              tickLine={false}
            />
            <YAxis
              domain={[0, Math.ceil(capacity * 1.05)]}
              tick={{ fontSize: 11, fill: "#64748b" }}
              axisLine={false}
              tickLine={false}
            />
            <Tooltip
              content={({ active, payload }) => (
                <TrendCustomTooltip
                  active={active}
                  payload={
                    payload as ReadonlyArray<TooltipPayloadEntry> | undefined
                  }
                  colorHex={colorHex}
                  granularity={granularity}
                />
              )}
            />
            <ReferenceLine
              y={capacity}
              stroke="#fda4af"
              strokeDasharray="4 4"
            />
            <Line
              type="monotone"
              dataKey="actualOccupied"
              stroke={colorHex}
              strokeWidth={2.25}
              dot={granularity === "day" ? { r: 3 } : false}
              activeDot={{ r: 4 }}
              connectNulls={false}
              isAnimationActive={false}
            />
            <Line
              type="monotone"
              dataKey="predictedOccupied"
              stroke={colorHex}
              strokeWidth={2.25}
              strokeDasharray="5 4"
              dot={{ r: 3 }}
              activeDot={{ r: 5 }}
              connectNulls={false}
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

interface TrendChartProps {
  trends: DashboardTrendsResponse;
  granularity: TrendGranularity;
  onGranularityChange: (next: TrendGranularity) => void;
}

export function TrendChart({
  trends,
  granularity,
  onGranularityChange,
}: TrendChartProps) {
  const [mobileTab, setMobileTab] = useState<VehicleType>("motor");
  const activeMeta =
    GRANULARITY_OPTIONS.find((opt) => opt.value === granularity) ??
    GRANULARITY_OPTIONS[1];

  return (
    <Card>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-base font-bold text-slate-900">
            Tren Okupansi Parkir
          </h2>
          <p className="mt-0.5 text-xs text-slate-500">{activeMeta.subtitle}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div
            className="inline-flex rounded-xl bg-slate-100 p-1"
            role="tablist"
            aria-label="Filter rentang waktu grafik"
          >
            {GRANULARITY_OPTIONS.map((opt) => {
              const active = granularity === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => onGranularityChange(opt.value)}
                  className={cn(
                    "rounded-lg px-3 py-1.5 text-xs font-semibold transition-all",
                    active
                      ? "bg-white text-slate-900 shadow-xs"
                      : "text-slate-600 hover:text-slate-900",
                  )}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>

          <div className="inline-flex rounded-xl bg-slate-100 p-1 md:hidden">
            {(["motor", "mobil"] as const).map((type) => (
              <button
                key={type}
                type="button"
                onClick={() => setMobileTab(type)}
                className={cn(
                  "rounded-lg px-3 py-1.5 text-xs font-semibold capitalize transition-all",
                  mobileTab === type
                    ? "bg-white text-slate-900 shadow-xs"
                    : "text-slate-600",
                )}
              >
                {type}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="mt-5 md:hidden">
        {mobileTab === "motor" ? (
          <SingleVehicleChart
            title="Sepeda Motor"
            colorHex="#059669"
            points={trends.motor}
            granularity={granularity}
          />
        ) : (
          <SingleVehicleChart
            title="Mobil"
            colorHex="#2563eb"
            points={trends.mobil}
            granularity={granularity}
          />
        )}
      </div>

      <div className="mt-5 hidden gap-8 md:grid md:grid-cols-2">
        <SingleVehicleChart
          title="Sepeda Motor"
          colorHex="#059669"
          points={trends.motor}
          granularity={granularity}
        />
        <SingleVehicleChart
          title="Mobil"
          colorHex="#2563eb"
          points={trends.mobil}
          granularity={granularity}
        />
      </div>
    </Card>
  );
}
