"use client";

import {
  Activity,
  CheckCircle2,
  Cpu,
  Plus,
  Radio,
  RefreshCw,
  Save,
  Settings2,
  Trash2,
  Wifi,
  WifiOff,
} from "lucide-react";
import { useState } from "react";
import { Card } from "@/components/ui/Card";
import { Skeleton } from "@/components/ui/Skeleton";
import { useAdminSensors, useSensorMutations } from "@/lib/hooks";
import type {
  SensorDetectionMode,
  SensorDeviceConfig,
  VehicleType,
} from "@/lib/types";
import { cn } from "@/lib/utils";

interface SensorFormState {
  deviceId: string;
  displayName: string;
  vehicleType: VehicleType;
  detectionMode: SensorDetectionMode;
  mobilThresholdMs: number;
  gateIn: string;
  gateOut: string;
  pinIn: number;
  pinOut: number;
  cooldownMs: number;
  enabled: boolean;
}

const DETECTION_MODE_LABELS: Record<SensorDetectionMode, string> = {
  auto: "Otomatis (Durasi IR)",
  motor: "Khusus Motor",
  mobil: "Khusus Mobil",
};

function toFormState(sensor: SensorDeviceConfig): SensorFormState {
  return {
    deviceId: sensor.deviceId,
    displayName: sensor.displayName,
    vehicleType: sensor.vehicleType,
    detectionMode: sensor.detectionMode ?? "auto",
    mobilThresholdMs: sensor.mobilThresholdMs ?? 600,
    gateIn: sensor.gateIn,
    gateOut: sensor.gateOut,
    pinIn: sensor.pinIn,
    pinOut: sensor.pinOut,
    cooldownMs: sensor.cooldownMs,
    enabled: sensor.enabled,
  };
}

function SensorCard({
  sensor,
  onSave,
  onDelete,
  isSaving,
}: {
  sensor: SensorDeviceConfig;
  onSave: (form: SensorFormState) => Promise<void>;
  onDelete: (deviceId: string) => Promise<void>;
  isSaving: boolean;
}) {
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState<SensorFormState>(() => toFormState(sensor));
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  const handleOpenEdit = () => {
    setForm(toFormState(sensor));
    setSavedNotice(null);
    setEditing((prev) => !prev);
  };

  const handleToggleEnabled = async () => {
    await onSave({
      ...toFormState(sensor),
      enabled: !sensor.enabled,
    });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await onSave({
      ...form,
      vehicleType: form.detectionMode === "mobil" ? "mobil" : "motor",
    });
    setSavedNotice("Pengaturan sensor disimpan.");
    setEditing(false);
  };

  const modeLabel = DETECTION_MODE_LABELS[sensor.detectionMode ?? "auto"];

  return (
    <Card className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div
            className={cn(
              "flex h-10 w-10 shrink-0 items-center justify-center rounded-xl",
              sensor.connected
                ? "bg-emerald-50 text-emerald-600"
                : "bg-slate-100 text-slate-500",
            )}
          >
            {sensor.connected ? (
              <Wifi className="h-5 w-5" />
            ) : (
              <WifiOff className="h-5 w-5" />
            )}
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-bold text-slate-900">
                {sensor.displayName}
              </h3>
              <span
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-semibold",
                  sensor.connected
                    ? "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-600/20"
                    : "bg-slate-100 text-slate-600 ring-1 ring-slate-300/60",
                )}
              >
                <span
                  className={cn(
                    "h-1.5 w-1.5 rounded-full",
                    sensor.connected
                      ? "animate-pulse bg-emerald-500"
                      : "bg-slate-400",
                  )}
                />
                {sensor.connected ? "Online" : "Offline"}
              </span>
            </div>
            <p className="mt-0.5 text-xs text-slate-500">
              <code className="font-mono text-slate-700">{sensor.deviceId}</code>{" "}
              • <span className="font-medium text-slate-700">{modeLabel}</span>
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={isSaving}
            onClick={handleToggleEnabled}
            className={cn(
              "rounded-lg px-2.5 py-1 text-xs font-semibold transition-colors",
              sensor.enabled
                ? "bg-blue-50 text-blue-700 hover:bg-blue-100"
                : "bg-slate-100 text-slate-500 hover:bg-slate-200",
            )}
          >
            {sensor.enabled ? "Aktif" : "Nonaktif"}
          </button>
          <button
            type="button"
            onClick={handleOpenEdit}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <Settings2 className="h-3.5 w-3.5" />
            <span>{editing ? "Tutup" : "Setting"}</span>
          </button>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-2.5 rounded-xl bg-slate-50 p-3 text-xs sm:grid-cols-4">
        <div>
          <p className="text-[11px] text-slate-400">Terakhir Aktif</p>
          <p className="mt-0.5 font-semibold text-slate-700">
            {sensor.lastSeenLabel}
          </p>
        </div>
        <div>
          <p className="text-[11px] text-slate-400">Event Hari Ini</p>
          <p className="mt-0.5 font-semibold text-slate-700 tabular-nums">
            {sensor.todayEvents}
          </p>
        </div>
        <div>
          <p className="text-[11px] text-slate-400">Pin GPIO</p>
          <p className="mt-0.5 font-mono font-semibold text-slate-700">
            In: {sensor.pinIn} • Out: {sensor.pinOut}
          </p>
        </div>
        <div>
          <p className="text-[11px] text-slate-400">Threshold / IP</p>
          <p className="mt-0.5 font-semibold text-slate-700 tabular-nums">
            {sensor.detectionMode === "auto"
              ? `${sensor.mobilThresholdMs} ms`
              : modeLabel}{" "}
            • {sensor.ipAddress ?? "-"}
          </p>
        </div>
      </div>

      {savedNotice && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
          <span>{savedNotice}</span>
        </div>
      )}

      {editing && (
        <form
          onSubmit={handleSubmit}
          className="space-y-3 border-t border-slate-100 pt-4 text-xs"
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="space-y-1">
              <span className="font-medium text-slate-700">Nama Tampilan</span>
              <input
                type="text"
                required
                value={form.displayName}
                onChange={(e) =>
                  setForm({ ...form, displayName: e.target.value })
                }
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-slate-900 focus:border-blue-500 focus:outline-none"
              />
            </label>

            <label className="space-y-1">
              <span className="font-medium text-slate-700">Mode Deteksi</span>
              <select
                value={form.detectionMode}
                onChange={(e) =>
                  setForm({
                    ...form,
                    detectionMode: e.target.value as SensorDetectionMode,
                  })
                }
                className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-slate-900 focus:border-blue-500 focus:outline-none"
              >
                <option value="auto">Otomatis (Durasi IR)</option>
                <option value="motor">Khusus Motor</option>
                <option value="mobil">Khusus Mobil</option>
              </select>
            </label>

            {form.detectionMode === "auto" && (
              <label className="space-y-1 sm:col-span-2">
                <span className="font-medium text-slate-700">
                  Batas Durasi Mobil (ms)
                </span>
                <input
                  type="number"
                  min={100}
                  max={10000}
                  step={50}
                  required
                  value={form.mobilThresholdMs}
                  onChange={(e) =>
                    setForm({
                      ...form,
                      mobilThresholdMs: Number(e.target.value),
                    })
                  }
                  className="w-full rounded-lg border border-slate-200 px-3 py-2 text-slate-900 focus:border-blue-500 focus:outline-none"
                />
              </label>
            )}

            <label className="space-y-1">
              <span className="font-medium text-slate-700">
                Label Sensor A (Masuk)
              </span>
              <input
                type="text"
                required
                value={form.gateIn}
                onChange={(e) => setForm({ ...form, gateIn: e.target.value })}
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-slate-900 focus:border-blue-500 focus:outline-none"
              />
            </label>

            <label className="space-y-1">
              <span className="font-medium text-slate-700">
                Label Sensor B (Keluar)
              </span>
              <input
                type="text"
                required
                value={form.gateOut}
                onChange={(e) => setForm({ ...form, gateOut: e.target.value })}
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-slate-900 focus:border-blue-500 focus:outline-none"
              />
            </label>

            <label className="space-y-1">
              <span className="font-medium text-slate-700">
                Pin GPIO Masuk
              </span>
              <input
                type="number"
                min={0}
                max={39}
                required
                value={form.pinIn}
                onChange={(e) =>
                  setForm({ ...form, pinIn: Number(e.target.value) })
                }
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-slate-900 focus:border-blue-500 focus:outline-none"
              />
            </label>

            <label className="space-y-1">
              <span className="font-medium text-slate-700">
                Pin GPIO Keluar
              </span>
              <input
                type="number"
                min={0}
                max={39}
                required
                value={form.pinOut}
                onChange={(e) =>
                  setForm({ ...form, pinOut: Number(e.target.value) })
                }
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-slate-900 focus:border-blue-500 focus:outline-none"
              />
            </label>

            <label className="space-y-1">
              <span className="font-medium text-slate-700">Cooldown (ms)</span>
              <input
                type="number"
                min={200}
                max={30000}
                step={100}
                required
                value={form.cooldownMs}
                onChange={(e) =>
                  setForm({ ...form, cooldownMs: Number(e.target.value) })
                }
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-slate-900 focus:border-blue-500 focus:outline-none"
              />
            </label>

            <div className="flex items-end pb-1">
              <label className="inline-flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  checked={form.enabled}
                  onChange={(e) =>
                    setForm({ ...form, enabled: e.target.checked })
                  }
                  className="h-4 w-4 rounded border-slate-300 text-blue-600"
                />
                <span className="font-medium text-slate-700">
                  Sensor aktif
                </span>
              </label>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
            <button
              type="button"
              disabled={isSaving}
              onClick={() => onDelete(sensor.deviceId)}
              className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium text-rose-600 hover:bg-rose-50"
            >
              <Trash2 className="h-3.5 w-3.5" />
              <span>Hapus</span>
            </button>

            <button
              type="submit"
              disabled={isSaving}
              className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
            >
              <Save className="h-3.5 w-3.5" />
              <span>Simpan</span>
            </button>
          </div>
        </form>
      )}
    </Card>
  );
}

export function SensorMonitoringView() {
  const sensorsQuery = useAdminSensors();
  const { saveMutation, deleteMutation } = useSensorMutations();
  const [showAddForm, setShowAddForm] = useState(false);
  const [newForm, setNewForm] = useState<SensorFormState>({
    deviceId: "",
    displayName: "",
    vehicleType: "motor",
    detectionMode: "auto",
    mobilThresholdMs: 600,
    gateIn: "Gerbang Masuk (Sensor A)",
    gateOut: "Gerbang Keluar (Sensor B)",
    pinIn: 18,
    pinOut: 19,
    cooldownMs: 1500,
    enabled: true,
  });

  const handleSave = async (form: SensorFormState) => {
    await saveMutation.mutateAsync(form);
  };

  const handleDelete = async (deviceId: string) => {
    await deleteMutation.mutateAsync(deviceId);
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newForm.deviceId.trim()) return;
    await saveMutation.mutateAsync({
      ...newForm,
      deviceId: newForm.deviceId.trim(),
      displayName: newForm.displayName.trim() || newForm.deviceId.trim(),
      vehicleType: newForm.detectionMode === "mobil" ? "mobil" : "motor",
    });
    setShowAddForm(false);
    setNewForm({
      deviceId: "",
      displayName: "",
      vehicleType: "motor",
      detectionMode: "auto",
      mobilThresholdMs: 600,
      gateIn: "Gerbang Masuk (Sensor A)",
      gateOut: "Gerbang Keluar (Sensor B)",
      pinIn: 18,
      pinOut: 19,
      cooldownMs: 1500,
      enabled: true,
    });
  };

  if (sensorsQuery.isLoading && !sensorsQuery.data) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-14" />
        <div className="grid gap-4 sm:grid-cols-3">
          <Skeleton className="h-24" />
          <Skeleton className="h-24" />
          <Skeleton className="h-24" />
        </div>
        <Skeleton className="h-56" />
      </div>
    );
  }

  const data = sensorsQuery.data;
  if (!data) {
    return (
      <Card>
        <p className="text-sm text-rose-600">
          Gagal memuat status sensor. Pastikan backend aktif.
        </p>
      </Card>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-bold tracking-tight text-slate-900">
          Sensor &amp; IoT
        </h1>

        <div className="flex items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-600 tabular-nums">
            <RefreshCw
              className={cn(
                "h-3 w-3 text-slate-400",
                sensorsQuery.isFetching && "animate-spin text-blue-600",
              )}
            />
            <span>Live {data.lastUpdatedLabel}</span>
          </span>
          <button
            type="button"
            onClick={() => setShowAddForm((prev) => !prev)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-blue-700"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Tambah Sensor</span>
          </button>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <Card className="flex items-center gap-3 p-4">
          <div
            className={cn(
              "flex h-10 w-10 items-center justify-center rounded-xl",
              data.summary.onlineCount > 0
                ? "bg-emerald-50 text-emerald-600"
                : "bg-amber-50 text-amber-600",
            )}
          >
            <Radio className="h-5 w-5" />
          </div>
          <div>
            <p className="text-xs text-slate-500">Koneksi ESP32</p>
            <p className="text-base font-bold text-slate-900">
              {data.summary.onlineCount} / {data.summary.totalConfigured} Online
            </p>
          </div>
        </Card>

        <Card className="flex items-center gap-3 p-4">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
            <Cpu className="h-5 w-5" />
          </div>
          <div>
            <p className="text-xs text-slate-500">Perangkat</p>
            <p className="text-base font-bold text-slate-900 tabular-nums">
              {data.summary.totalConfigured} Node
            </p>
          </div>
        </Card>

        <Card className="flex items-center gap-3 p-4">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
            <Activity className="h-5 w-5" />
          </div>
          <div>
            <p className="text-xs text-slate-500">Event Hari Ini</p>
            <p className="text-base font-bold text-slate-900 tabular-nums">
              {data.summary.todayRealEvents} Event
            </p>
          </div>
        </Card>
      </div>

      {showAddForm && (
        <Card>
          <h2 className="text-sm font-bold text-slate-900">
            Tambah Sensor ESP32
          </h2>
          <form
            onSubmit={handleCreate}
            className="mt-3 grid gap-3 text-xs sm:grid-cols-2 lg:grid-cols-4"
          >
            <label className="space-y-1">
              <span className="font-medium text-slate-700">Device ID</span>
              <input
                type="text"
                required
                placeholder="esp32-motor-01"
                value={newForm.deviceId}
                onChange={(e) =>
                  setNewForm({ ...newForm, deviceId: e.target.value })
                }
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-slate-900 focus:border-blue-500 focus:outline-none"
              />
            </label>

            <label className="space-y-1">
              <span className="font-medium text-slate-700">Nama Tampilan</span>
              <input
                type="text"
                placeholder="ESP32 Demo Gerbang"
                value={newForm.displayName}
                onChange={(e) =>
                  setNewForm({ ...newForm, displayName: e.target.value })
                }
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-slate-900 focus:border-blue-500 focus:outline-none"
              />
            </label>

            <label className="space-y-1">
              <span className="font-medium text-slate-700">Mode Deteksi</span>
              <select
                value={newForm.detectionMode}
                onChange={(e) =>
                  setNewForm({
                    ...newForm,
                    detectionMode: e.target.value as SensorDetectionMode,
                  })
                }
                className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-slate-900 focus:border-blue-500 focus:outline-none"
              >
                <option value="auto">Otomatis (Durasi IR)</option>
                <option value="motor">Khusus Motor</option>
                <option value="mobil">Khusus Mobil</option>
              </select>
            </label>

            <div className="flex items-end gap-2">
              <button
                type="submit"
                disabled={saveMutation.isPending}
                className="w-full rounded-xl bg-blue-600 px-4 py-2 font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
              >
                Simpan
              </button>
            </div>
          </form>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        {data.sensors.map((sensor) => (
          <SensorCard
            key={sensor.deviceId}
            sensor={sensor}
            onSave={handleSave}
            onDelete={handleDelete}
            isSaving={saveMutation.isPending || deleteMutation.isPending}
          />
        ))}
      </div>

      <Card>
        <h2 className="text-base font-bold text-slate-900">
          Log Deteksi ESP32
        </h2>

        {data.recentEvents.length === 0 ? (
          <div className="mt-4 rounded-xl border border-dashed border-slate-200 bg-slate-50/70 p-6 text-center text-xs text-slate-500">
            Belum ada event deteksi hari ini.
          </div>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="py-2">Waktu</th>
                  <th className="py-2">Perangkat</th>
                  <th className="py-2">Gerbang</th>
                  <th className="py-2">Kendaraan</th>
                  <th className="py-2">Durasi IR</th>
                  <th className="py-2">Arah</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.recentEvents.map((evt) => (
                  <tr key={evt.id}>
                    <td className="py-2 tabular-nums text-slate-600">
                      {evt.timestampLabel}
                    </td>
                    <td className="py-2 font-mono text-slate-700">
                      {evt.deviceId ?? "-"}
                    </td>
                    <td className="py-2 font-medium text-slate-900">
                      {evt.gateName}
                    </td>
                    <td className="py-2">
                      <span
                        className={cn(
                          "rounded-md px-2 py-0.5 text-[11px] font-semibold capitalize",
                          evt.vehicleType === "mobil"
                            ? "bg-indigo-50 text-indigo-700"
                            : "bg-sky-50 text-sky-700",
                        )}
                      >
                        {evt.vehicleType}
                      </span>
                    </td>
                    <td className="py-2 tabular-nums text-slate-600">
                      {evt.durationMs != null ? `${evt.durationMs} ms` : "-"}
                    </td>
                    <td className="py-2">
                      <span
                        className={cn(
                          "rounded-md px-2 py-0.5 text-[11px] font-semibold",
                          evt.direction === "IN"
                            ? "bg-emerald-50 text-emerald-700"
                            : "bg-slate-100 text-slate-700",
                        )}
                      >
                        {evt.direction}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
