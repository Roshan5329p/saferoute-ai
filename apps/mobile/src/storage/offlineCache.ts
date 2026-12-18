import * as SQLite from "expo-sqlite";
import { OFFLINE_CACHE_TTL_MS, QueuedReportItem, isCacheStale } from "./offlineSync";

export type QueuedHazardReport = QueuedReportItem;

const DB_NAME = "saferoute_offline_v1.db";

let _dbPromise: Promise<SQLite.SQLiteDatabase> | null = null;

async function ensureQueueColumns(db: SQLite.SQLiteDatabase): Promise<void> {
  const cols = await db.getAllAsync<{ name: string }>("PRAGMA table_info(offline_report_queue)");
  const names = new Set(cols.map((c) => c.name));
  if (!names.has("attempts")) {
    await db.execAsync("ALTER TABLE offline_report_queue ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0;");
  }
  if (!names.has("last_error")) {
    await db.execAsync("ALTER TABLE offline_report_queue ADD COLUMN last_error TEXT;");
  }
  if (!names.has("sync_status")) {
    await db.execAsync("ALTER TABLE offline_report_queue ADD COLUMN sync_status TEXT NOT NULL DEFAULT 'pending';");
  }
}

async function getDb(): Promise<SQLite.SQLiteDatabase> {
  if (!_dbPromise) {
    _dbPromise = (async () => {
      const db = await SQLite.openDatabaseAsync(DB_NAME);
      await db.execAsync(`
        CREATE TABLE IF NOT EXISTS app_settings (
          key TEXT PRIMARY KEY NOT NULL,
          value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS cached_routes (
          route_key TEXT PRIMARY KEY NOT NULL,
          payload_json TEXT NOT NULL,
          updated_at_utc TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS cached_segments (
          segment_id TEXT PRIMARY KEY NOT NULL,
          payload_json TEXT NOT NULL,
          updated_at_utc TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS cached_hazards (
          cache_key TEXT PRIMARY KEY NOT NULL,
          payload_json TEXT NOT NULL,
          updated_at_utc TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS offline_report_queue (
          local_id TEXT PRIMARY KEY NOT NULL,
          payload_json TEXT NOT NULL,
          created_at_utc TEXT NOT NULL,
          attempts INTEGER NOT NULL DEFAULT 0,
          last_error TEXT,
          sync_status TEXT NOT NULL DEFAULT 'pending'
        );
        CREATE TABLE IF NOT EXISTS active_journey_state (
          key TEXT PRIMARY KEY NOT NULL,
          payload_json TEXT NOT NULL,
          updated_at_utc TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS diagnostic_events (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          created_at_utc TEXT NOT NULL,
          source TEXT NOT NULL,
          error_code TEXT NOT NULL,
          detail TEXT NOT NULL
        );
      `);
      await ensureQueueColumns(db);
      return db;
    })();
  }
  return _dbPromise;
}

export async function getSetting(key: string): Promise<string | null> {
  const db = await getDb();
  const row = await db.getFirstAsync<{ value: string }>(
    "SELECT value FROM app_settings WHERE key = ?",
    [key]
  );
  return row ? row.value : null;
}

export async function setSetting(key: string, value: string): Promise<void> {
  const db = await getDb();
  await db.runAsync(
    "INSERT INTO app_settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
    [key, value]
  );
}

export async function recordDiagnosticEvent(source: string, errorCode: string, detail: string): Promise<void> {
  try {
    const db = await getDb();
    const now = new Date().toISOString();
    // Sanitize detail string to avoid accidental credential or coordinate dumps
    const safeDetail = detail.slice(0, 220);
    await db.runAsync(
      "INSERT INTO diagnostic_events (created_at_utc, source, error_code, detail) VALUES (?, ?, ?, ?)",
      [now, source, errorCode, safeDetail]
    );
    await db.runAsync(
      "DELETE FROM diagnostic_events WHERE id NOT IN (SELECT id FROM diagnostic_events ORDER BY id DESC LIMIT 100)"
    );
  } catch {
    // Only ignore if SQLite itself has not mounted yet
  }
}

export async function listDiagnosticEvents(limit: number = 20): Promise<
  Array<{ id: number; created_at_utc: string; source: string; error_code: string; detail: string }>
> {
  const db = await getDb();
  return db.getAllAsync(
    "SELECT id, created_at_utc, source, error_code, detail FROM diagnostic_events ORDER BY id DESC LIMIT ?",
    [limit]
  );
}

export async function saveActiveJourneyState(state: Record<string, unknown>): Promise<void> {
  const db = await getDb();
  await db.runAsync(
    "INSERT INTO active_journey_state (key, payload_json, updated_at_utc) VALUES ('current', ?, ?) ON CONFLICT(key) DO UPDATE SET payload_json = excluded.payload_json, updated_at_utc = excluded.updated_at_utc",
    [JSON.stringify(state), new Date().toISOString()]
  );
}

export async function getActiveJourneyState(): Promise<{ payload: Record<string, any>; updated_at_utc: string } | null> {
  const db = await getDb();
  const row = await db.getFirstAsync<{ payload_json: string; updated_at_utc: string }>(
    "SELECT payload_json, updated_at_utc FROM active_journey_state WHERE key = 'current'"
  );
  if (!row) return null;
  return { payload: JSON.parse(row.payload_json), updated_at_utc: row.updated_at_utc };
}

export async function clearActiveJourneyState(): Promise<void> {
  const db = await getDb();
  await db.runAsync("DELETE FROM active_journey_state WHERE key = 'current'");
}

export async function saveCachedRoute(routeKey: string, payload: unknown): Promise<void> {
  const db = await getDb();
  const now = new Date().toISOString();
  await db.runAsync(
    "INSERT INTO cached_routes (route_key, payload_json, updated_at_utc) VALUES (?, ?, ?) ON CONFLICT(route_key) DO UPDATE SET payload_json = excluded.payload_json, updated_at_utc = excluded.updated_at_utc",
    [routeKey, JSON.stringify(payload), now]
  );
}

export async function getLatestCachedRoute(): Promise<{ payload: any; updated_at_utc: string; isStale: boolean } | null> {
  const db = await getDb();
  const row = await db.getFirstAsync<{ payload_json: string; updated_at_utc: string }>(
    "SELECT payload_json, updated_at_utc FROM cached_routes ORDER BY updated_at_utc DESC LIMIT 1"
  );
  if (!row) return null;
  return {
    payload: JSON.parse(row.payload_json),
    updated_at_utc: row.updated_at_utc,
    isStale: isCacheStale(row.updated_at_utc, OFFLINE_CACHE_TTL_MS.routes),
  };
}

export async function saveCachedSegmentProfile(segmentId: string, payload: unknown): Promise<void> {
  const db = await getDb();
  const now = new Date().toISOString();
  await db.runAsync(
    "INSERT INTO cached_segments (segment_id, payload_json, updated_at_utc) VALUES (?, ?, ?) ON CONFLICT(segment_id) DO UPDATE SET payload_json = excluded.payload_json, updated_at_utc = excluded.updated_at_utc",
    [segmentId, JSON.stringify(payload), now]
  );
}

export async function getCachedSegmentProfile(
  segmentId: string
): Promise<{ payload: any; updated_at_utc: string; isStale: boolean } | null> {
  const db = await getDb();
  const row = await db.getFirstAsync<{ payload_json: string; updated_at_utc: string }>(
    "SELECT payload_json, updated_at_utc FROM cached_segments WHERE segment_id = ?",
    [segmentId]
  );
  if (!row) return null;
  return {
    payload: JSON.parse(row.payload_json),
    updated_at_utc: row.updated_at_utc,
    isStale: isCacheStale(row.updated_at_utc, OFFLINE_CACHE_TTL_MS.segments),
  };
}

export async function saveCachedHazards(cacheKey: string, payload: unknown): Promise<void> {
  const db = await getDb();
  const now = new Date().toISOString();
  await db.runAsync(
    "INSERT INTO cached_hazards (cache_key, payload_json, updated_at_utc) VALUES (?, ?, ?) ON CONFLICT(cache_key) DO UPDATE SET payload_json = excluded.payload_json, updated_at_utc = excluded.updated_at_utc",
    [cacheKey, JSON.stringify(payload), now]
  );
}

export async function getLatestCachedHazards(): Promise<{ payload: any; updated_at_utc: string; isStale: boolean } | null> {
  const db = await getDb();
  const row = await db.getFirstAsync<{ payload_json: string; updated_at_utc: string }>(
    "SELECT payload_json, updated_at_utc FROM cached_hazards ORDER BY updated_at_utc DESC LIMIT 1"
  );
  if (!row) return null;
  return {
    payload: JSON.parse(row.payload_json),
    updated_at_utc: row.updated_at_utc,
    isStale: isCacheStale(row.updated_at_utc, OFFLINE_CACHE_TTL_MS.hazards),
  };
}

export async function enqueueOfflineReport(payload: Record<string, any>): Promise<QueuedReportItem> {
  const db = await getDb();
  const localId = `offline-${Date.now()}-${Math.floor(Math.random() * 100000)}`;
  const now = new Date().toISOString();
  const payloadWithId = { ...payload, client_report_id: payload.client_report_id || localId };
  await db.runAsync(
    "INSERT INTO offline_report_queue (local_id, payload_json, created_at_utc, attempts, last_error, sync_status) VALUES (?, ?, ?, 0, NULL, 'pending')",
    [localId, JSON.stringify(payloadWithId), now]
  );
  return { local_id: localId, payload: payloadWithId, created_at_utc: now, attempts: 0, last_error: null, sync_status: "pending" };
}

export async function listOfflineReports(): Promise<QueuedReportItem[]> {
  const db = await getDb();
  const rows = await db.getAllAsync<{
    local_id: string;
    payload_json: string;
    created_at_utc: string;
    attempts: number;
    last_error: string | null;
    sync_status: string;
  }>("SELECT local_id, payload_json, created_at_utc, attempts, last_error, sync_status FROM offline_report_queue ORDER BY created_at_utc DESC");
  return rows.map((r) => ({
    local_id: r.local_id,
    payload: JSON.parse(r.payload_json),
    created_at_utc: r.created_at_utc,
    attempts: r.attempts,
    last_error: r.last_error,
    sync_status: r.sync_status === "conflict_failed" ? "conflict_failed" : "pending",
  }));
}

export async function markOfflineReportFailure(
  localId: string,
  errorMsg: string,
  permanent: boolean
): Promise<void> {
  const db = await getDb();
  const nextStatus = permanent ? "conflict_failed" : "pending";
  await db.runAsync(
    "UPDATE offline_report_queue SET attempts = attempts + 1, last_error = ?, sync_status = ? WHERE local_id = ?",
    [errorMsg.slice(0, 200), nextStatus, localId]
  );
}

export async function removeOfflineReport(localId: string): Promise<void> {
  const db = await getDb();
  await db.runAsync("DELETE FROM offline_report_queue WHERE local_id = ?", [localId]);
}

export async function getCacheStats(): Promise<{
  routes: number;
  segments: number;
  hazards: number;
  queuedReports: number;
}> {
  const db = await getDb();
  const r = await db.getFirstAsync<{ c: number }>("SELECT COUNT(*) as c FROM cached_routes");
  const s = await db.getFirstAsync<{ c: number }>("SELECT COUNT(*) as c FROM cached_segments");
  const h = await db.getFirstAsync<{ c: number }>("SELECT COUNT(*) as c FROM cached_hazards");
  const q = await db.getFirstAsync<{ c: number }>("SELECT COUNT(*) as c FROM offline_report_queue");
  return {
    routes: r?.c ?? 0,
    segments: s?.c ?? 0,
    hazards: h?.c ?? 0,
    queuedReports: q?.c ?? 0,
  };
}

export async function clearOfflineCache(): Promise<void> {
  const db = await getDb();
  await db.execAsync("DELETE FROM cached_routes; DELETE FROM cached_segments; DELETE FROM cached_hazards;");
}
