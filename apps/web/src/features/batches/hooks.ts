"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";

import { api, isNetworkError, qs } from "@/lib/api/client";
import type {
  Batch,
  BatchDetail,
  BatchStatus,
  CropCriteria,
  IngestResult,
  Inspection,
  Measurement,
  Page,
} from "@/lib/api/types";
import { enqueue } from "@/lib/offline/sync";
import { useCachedQuery } from "@/lib/queries";
import { useSession } from "@/lib/session";
import { uuid } from "@/lib/utils";

export function useBatches(params: { status?: BatchStatus | ""; q?: string; limit?: number } = {}) {
  const path = `/batches${qs({ status: params.status, q: params.q, limit: params.limit ?? 100 })}`;
  return useCachedQuery<Page<Batch>>(["batches", params], path);
}

export function useBatch(id: string | null | undefined) {
  return useCachedQuery<BatchDetail>(["batch", id], id ? `/batches/${id}` : null);
}

export function measurementsPath(batchId: string, opts: { from?: string; limit?: number } = {}) {
  return `/batches/${batchId}/measurements${qs({ from: opts.from, limit: opts.limit ?? 1000 })}`;
}

/** Measurements shown on the batch page (also saved for offline use in advance). */
export const BATCH_PAGE_MEASUREMENTS = 200;

export function useMeasurements(
  batchId: string | null | undefined,
  opts: { from?: string; limit?: number; refetchInterval?: number } = {},
) {
  const path = batchId ? measurementsPath(batchId, opts) : null;
  return useCachedQuery<Page<Measurement>>(["measurements", batchId, opts.from, opts.limit], path, {
    refetchInterval: opts.refetchInterval,
  });
}

export function useInspections(batchId: string) {
  return useCachedQuery<Inspection[]>(["inspections", batchId], `/batches/${batchId}/inspections`);
}

export function useCriteria() {
  return useCachedQuery<CropCriteria[]>(["criteria"], "/crop-criteria");
}

export type BatchInput = {
  harvest_date: string;
  quantity_value: number | null;
  quantity_unit: "KG" | "BAGS_100KG";
  storage_location: string;
  notes: string | null;
};

export type CreateOutcome = { kind: "created"; batch: BatchDetail } | { kind: "queued"; id: string };

/** Create a batch; when offline, queue it with a client id so replay is idempotent. */
export function useCreateBatch() {
  const qc = useQueryClient();
  const { user } = useSession();
  return useMutation({
    mutationFn: async (input: BatchInput): Promise<CreateOutcome> => {
      const id = uuid();
      const body = { id, crop_type: "MAIZE", ...input };
      if (typeof navigator !== "undefined" && !navigator.onLine) {
        await enqueue({ id, userId: user!.id, kind: "create_batch", path: "/batches", body, label: input.storage_location });
        return { kind: "queued", id };
      }
      try {
        return { kind: "created", batch: await api.post<BatchDetail>("/batches", body) };
      } catch (err) {
        if (isNetworkError(err) && user) {
          await enqueue({ id, userId: user.id, kind: "create_batch", path: "/batches", body, label: input.storage_location });
          return { kind: "queued", id };
        }
        throw err;
      }
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["batches"] }),
  });
}

export type UpdateOutcome = { kind: "updated"; batch: BatchDetail } | { kind: "queued"; id: string };

/**
 * Update a batch. `expected_updated_at` (the version the edit is based on) lets the server
 * reject an edit that would overwrite someone else's change. Offline, the edit is queued and
 * replayed later with the same version check.
 */
export function useUpdateBatch(id: string, opts: { label?: string } = {}) {
  const qc = useQueryClient();
  const { user } = useSession();
  return useMutation({
    mutationFn: async (
      patch: Partial<BatchInput> & { status?: BatchStatus; expected_updated_at?: string },
    ): Promise<UpdateOutcome> => {
      const queue = async () => {
        const key = uuid();
        await enqueue({
          id: key,
          userId: user!.id,
          kind: "update_batch",
          method: "PATCH",
          path: `/batches/${id}`,
          body: patch,
          label: opts.label ?? id.slice(0, 8),
          // keep causal order with an offline-created batch of the same id
          dependsOn: id,
        });
        return { kind: "queued" as const, id: key };
      };
      if (typeof navigator !== "undefined" && !navigator.onLine && user) return queue();
      try {
        return { kind: "updated", batch: await api.patch<BatchDetail>(`/batches/${id}`, patch) };
      } catch (err) {
        if (isNetworkError(err) && user) return queue();
        throw err;
      }
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["batch", id] });
      void qc.invalidateQueries({ queryKey: ["batches"] });
      void qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
  });
}

export function useDeleteBatch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.delete(`/batches/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["batches"] }),
  });
}

export type ManualInput = {
  measured_at: string;
  grain_moisture_pct: number | null;
  /** Handheld-meter assessment: 2-10 samples (then grain_moisture_pct must be null). */
  samples?: number[];
  meter_model?: string | null;
  temperature_c: number | null;
  relative_humidity_pct: number | null;
  moisture_method: "manual_entry" | "calibrated_meter";
  note: string | null;
};

export type ManualOutcome = { kind: "stored"; result: IngestResult } | { kind: "queued"; id: string };

/** Record a manual measurement; queued offline with a client event_id (idempotent). */
export function useManualMeasurement(batchId: string, opts: { dependsOn?: string; label?: string } = {}) {
  const qc = useQueryClient();
  const { user } = useSession();
  return useMutation({
    mutationFn: async (input: ManualInput): Promise<ManualOutcome> => {
      const eventId = uuid();
      const path = `/batches/${batchId}/measurements/manual`;
      const body = { event_id: eventId, ...input };
      const label =
        opts.label ??
        (input.samples?.length
          ? input.samples.map((s) => `${s}%`).join(" / ")
          : input.grain_moisture_pct !== null
            ? `${input.grain_moisture_pct}%`
            : input.measured_at);
      const queue = async () => {
        await enqueue({ id: eventId, userId: user!.id, kind: "manual_measurement", path, body, label, dependsOn: opts.dependsOn });
        return { kind: "queued" as const, id: eventId };
      };
      if (opts.dependsOn || (typeof navigator !== "undefined" && !navigator.onLine)) return queue();
      try {
        return { kind: "stored", result: await api.post<IngestResult>(path, body) };
      } catch (err) {
        if (isNetworkError(err) && user) return queue();
        throw err;
      }
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["measurements", batchId] });
      void qc.invalidateQueries({ queryKey: ["batch", batchId] });
      void qc.invalidateQueries({ queryKey: ["alerts"] });
      void qc.invalidateQueries({ queryKey: ["alerts-count"] });
      void qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
  });
}
