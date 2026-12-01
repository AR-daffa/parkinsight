import { StatusBadge } from "@/components/ui/Badge";
import { Card } from "@/components/ui/Card";

export default function PanduanPage() {
  return (
    <div className="space-y-5">
      <h1 className="text-xl font-bold tracking-tight text-slate-900">
        Panduan & Informasi Parkir
      </h1>

      <Card>
        <h2 className="text-base font-bold text-slate-900">
          Indikator Status Kepadatan
        </h2>
        <div className="mt-4 divide-y divide-slate-100">
          <div className="flex flex-col gap-2 py-3 first:pt-0 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-center gap-3">
              <StatusBadge status="tersedia" className="w-28 justify-center" />
              <span className="text-xs font-semibold text-slate-800">
                Keterisian &lt; 70%
              </span>
            </div>
            <p className="text-xs text-slate-500">Slot longgar</p>
          </div>

          <div className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-center gap-3">
              <StatusBadge status="waspada" className="w-28 justify-center" />
              <span className="text-xs font-semibold text-slate-800">
                Keterisian 70% – 89%
              </span>
            </div>
            <p className="text-xs text-slate-500">Cek estimasi +10 menit</p>
          </div>

          <div className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-center gap-3">
              <StatusBadge
                status="hampir_penuh"
                className="w-28 justify-center"
              />
              <span className="text-xs font-semibold text-slate-800">
                Keterisian 90% – 99%
              </span>
            </div>
            <p className="text-xs text-slate-500">Slot terbatas</p>
          </div>

          <div className="flex flex-col gap-2 py-3 last:pb-0 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-center gap-3">
              <StatusBadge status="penuh" className="w-28 justify-center" />
              <span className="text-xs font-semibold text-slate-800">
                Keterisian 100%
              </span>
            </div>
            <p className="text-xs text-slate-500">Gunakan lokasi alternatif</p>
          </div>
        </div>
      </Card>

      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <h2 className="text-base font-bold text-slate-900">
            Lokasi Alternatif
          </h2>
          <p className="mt-2 text-xs text-slate-600">
            Area parkir{" "}
            <strong className="font-semibold text-slate-800">
              Perpustakaan Utama UIN Jakarta
            </strong>{" "}
            saat kapasitas Triguna penuh.
          </p>
        </Card>

        <Card>
          <h2 className="text-base font-bold text-slate-900">
            Jam Operasional
          </h2>
          <p className="mt-2 text-xs text-slate-600">
            06:00 – 22:00 WIB (Senin – Sabtu) · 3.000 Motor, 50 Mobil.
          </p>
        </Card>
      </div>
    </div>
  );
}
