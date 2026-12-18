/**
 * Pure TypeScript offline cache freshness & idempotent queue sync helpers.
 */

export const OFFLINE_CACHE_TTL_MS = {
  routes: 24 * 60 * 60 * 1000, // 24 hours
  segments: 24 * 60 * 60 * 1000, // 24 hours
  hazards: 6 * 60 * 60 * 1000, // 6 hours
} as const;

export interface QueuedReportItem {
  local_id: string;
  payload: Record<string, unknown>;
  created_at_utc: string;
  attempts?: number;
  last_error?: string | null;
  sync_status?: "pending" | "conflict_failed";
}

export interface SyncAdapter {
  submitReport: (payload: Record<string, unknown> & { client_report_id: string }) => Promise<unknown>;
  removeOfflineReport: (localId: string) => Promise<void>;
  markReportAttemptFailure: (localId: string, errorMsg: string, permanent: boolean) => Promise<void>;
}

export interface SyncBatchResult {
  syncedCount: number;
  permanentFailureCount: number;
  abortedByNetwork: boolean;
}

export function isCacheStale(updatedAtUtc: string, ttlMs: number, nowMs: number = Date.now()): boolean {
  const ts = Date.parse(updatedAtUtc);
  if (Number.isNaN(ts)) return true;
  return nowMs - ts > ttlMs;
}

export async function runIdempotentReportSync(
  queuedItems: QueuedReportItem[],
  adapter: SyncAdapter
): Promise<SyncBatchResult> {
  let syncedCount = 0;
  let permanentFailureCount = 0;
  let abortedByNetwork = false;

  for (const item of queuedItems) {
    if (item.sync_status === "conflict_failed") {
      permanentFailureCount += 1;
      continue;
    }

    const payloadWithId = {
      ...item.payload,
      client_report_id: String(item.payload.client_report_id || item.local_id),
    };

    try {
      await adapter.submitReport(payloadWithId);
      await adapter.removeOfflineReport(item.local_id);
      syncedCount += 1;
    } catch (err: unknown) {
      const status = typeof err === "object" && err !== null && "status" in err ? Number((err as { status: unknown }).status) : 0;
      const msg = err instanceof Error ? err.message : "Sync failed";

      // Permanent validation / conflict 4xx (except 401 auth expired or 429 rate-limit) should not poison remaining queue items
      if (status >= 400 && status < 500 && status !== 401 && status !== 429 && status !== 408) {
        await adapter.markReportAttemptFailure(item.local_id, msg, true);
        permanentFailureCount += 1;
        continue;
      }

      await adapter.markReportAttemptFailure(item.local_id, msg, false);
      abortedByNetwork = true;
      break;
    }
  }

  return { syncedCount, permanentFailureCount, abortedByNetwork };
}
