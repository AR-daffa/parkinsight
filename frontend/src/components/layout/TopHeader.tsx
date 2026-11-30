"use client";

import { CalendarClock, Menu } from "lucide-react";
import Image from "next/image";
import { useState } from "react";
import { ArrivalPlannerModal } from "@/components/dashboard/ArrivalPlannerModal";
import { OPERATIONAL_HOURS } from "@/lib/constants";

interface TopHeaderProps {
  onOpenMobileMenu: () => void;
  showArrivalPlanner?: boolean;
}

export function TopHeader({
  onOpenMobileMenu,
  showArrivalPlanner = true,
}: TopHeaderProps) {
  const [plannerOpen, setPlannerOpen] = useState(false);

  return (
    <>
      <header className="sticky top-0 z-20 border-b border-slate-200/80 bg-white/95 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between gap-3 px-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={onOpenMobileMenu}
              aria-label="Buka menu navigasi"
              className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-700 hover:bg-slate-50 md:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>

            <div className="flex items-center gap-2.5 md:hidden">
              <div className="relative h-8 w-8 shrink-0 overflow-hidden rounded-lg bg-blue-600">
                <Image
                  src="/images/logo-parkinsight.jpeg"
                  alt="Logo ParkInsight"
                  fill
                  sizes="32px"
                  className="scale-[1.34] object-cover"
                />
              </div>
              <span className="text-sm font-bold text-slate-900">
                ParkInsight
              </span>
            </div>

            <span className="hidden truncate text-xs font-medium text-slate-500 md:inline">
              Lahan Parkir Triguna — UIN Syarif Hidayatullah Jakarta
            </span>
          </div>

          <div className="flex shrink-0 items-center gap-3">
            <span className="hidden text-xs font-medium text-slate-500 tabular-nums lg:inline">
              {OPERATIONAL_HOURS.label}
            </span>

            {showArrivalPlanner && (
              <button
                type="button"
                onClick={() => setPlannerOpen(true)}
                className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-3 py-2 text-xs font-semibold text-white shadow-xs transition-colors hover:bg-blue-700 active:bg-blue-800 sm:px-3.5"
              >
                <CalendarClock className="h-3.5 w-3.5 shrink-0" />
                <span className="sm:hidden">Cek Kedatangan</span>
                <span className="hidden sm:inline">Cek Rencana Kedatangan</span>
              </button>
            )}
          </div>
        </div>
      </header>

      {showArrivalPlanner && (
        <ArrivalPlannerModal
          open={plannerOpen}
          onClose={() => setPlannerOpen(false)}
        />
      )}
    </>
  );
}
