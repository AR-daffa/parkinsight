"use client";

import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  deleteSensorConfig,
  getAdminMonitoring,
  getAdminSensors,
  getArrivalForecast,
  getDashboardSummary,
  getDashboardTrends,
  getParkingPatterns,
  getShiftReports,
  saveSensorSettings,
  setSimulatorPlayback,
  submitCalibration,
  submitVehicleConfig,
  switchSimulationScenario,
} from "./api";
import { DASHBOARD_POLL_INTERVAL_MS } from "./constants";
import type {
  SimulationScenario,
  TrendGranularity,
  VehicleType,
} from "./types";

export const queryKeys = {
  summary: ["dashboard", "summary"] as const,
  trends: (granularity: TrendGranularity) =>
    ["dashboard", "trends", granularity] as const,
  forecast: (vehicleType: VehicleType, day: string, time: string) =>
    ["dashboard", "forecast", vehicleType, day, time] as const,
  patterns: (vehicleType: VehicleType) => ["patterns", vehicleType] as const,
  adminSensors: ["admin", "sensors"] as const,
  adminMonitoring: ["admin", "monitoring"] as const,
  shiftReports: (vehicleType: VehicleType | "all") =>
    ["admin", "reports", vehicleType] as const,
};

/**
 * Mengambil ringkasan okupansi & prediksi dengan auto-refresh tanpa kedip
 * berkat placeholderData: keepPreviousData.
 */
export function useDashboardSummary() {
  return useQuery({
    queryKey: queryKeys.summary,
    queryFn: getDashboardSummary,
    refetchInterval: DASHBOARD_POLL_INTERVAL_MS,
    placeholderData: keepPreviousData,
  });
}

export function useDashboardTrends(granularity: TrendGranularity = "hour") {
  return useQuery({
    queryKey: queryKeys.trends(granularity),
    queryFn: () => getDashboardTrends(undefined, granularity),
    refetchInterval: DASHBOARD_POLL_INTERVAL_MS,
    placeholderData: keepPreviousData,
  });
}

export function useArrivalForecast(
  vehicleType: VehicleType,
  day: string,
  time: string,
  enabled = true,
) {
  return useQuery({
    queryKey: queryKeys.forecast(vehicleType, day, time),
    queryFn: () => getArrivalForecast(vehicleType, day, time),
    enabled,
    placeholderData: keepPreviousData,
  });
}

export function useParkingPatterns(vehicleType: VehicleType) {
  return useQuery({
    queryKey: queryKeys.patterns(vehicleType),
    queryFn: () => getParkingPatterns(vehicleType),
    placeholderData: keepPreviousData,
  });
}

export function useAdminMonitoring() {
  return useQuery({
    queryKey: queryKeys.adminMonitoring,
    queryFn: getAdminMonitoring,
    refetchInterval: DASHBOARD_POLL_INTERVAL_MS,
    placeholderData: keepPreviousData,
  });
}

export function useShiftReports(vehicleType: VehicleType | "all") {
  return useQuery({
    queryKey: queryKeys.shiftReports(vehicleType),
    queryFn: () => getShiftReports(vehicleType),
    placeholderData: keepPreviousData,
  });
}

export function useSimulatorMutations() {
  const queryClient = useQueryClient();

  const invalidateAll = async () => {
    await queryClient.invalidateQueries();
  };

  const scenarioMutation = useMutation({
    mutationFn: (scenario: SimulationScenario) =>
      switchSimulationScenario(scenario),
    onSuccess: invalidateAll,
  });

  const playbackMutation = useMutation({
    mutationFn: ({
      running,
      speed,
    }: {
      running: boolean;
      speed?: 1 | 10 | 60;
    }) => setSimulatorPlayback(running, speed),
    onSuccess: invalidateAll,
  });

  const calibrationMutation = useMutation({
    mutationFn: submitCalibration,
    onSuccess: invalidateAll,
  });

  const configMutation = useMutation({
    mutationFn: submitVehicleConfig,
    onSuccess: invalidateAll,
  });

  return {
    scenarioMutation,
    playbackMutation,
    calibrationMutation,
    configMutation,
  };
}

export function useAdminSensors() {
  return useQuery({
    queryKey: queryKeys.adminSensors,
    queryFn: getAdminSensors,
    refetchInterval: 3_000,
    placeholderData: keepPreviousData,
  });
}

export function useSensorMutations() {
  const queryClient = useQueryClient();

  const invalidateSensors = async () => {
    await queryClient.invalidateQueries({ queryKey: queryKeys.adminSensors });
    await queryClient.invalidateQueries({ queryKey: queryKeys.summary });
  };

  const saveMutation = useMutation({
    mutationFn: saveSensorSettings,
    onSuccess: invalidateSensors,
  });

  const deleteMutation = useMutation({
    mutationFn: deleteSensorConfig,
    onSuccess: invalidateSensors,
  });

  return { saveMutation, deleteMutation };
}
