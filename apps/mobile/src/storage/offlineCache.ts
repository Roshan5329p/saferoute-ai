import * as SQLite from "expo-sqlite";

const DB_NAME = "saferoute_offline_v1.db";

let _dbPromise: Promise<SQLite.SQLiteDatabase> | null = null;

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
          created_at_utc TEXT NOT NULL
        );
      `);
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

export async function saveCachedRoute(routeKey: string, payload: unknown): Promise<void> {
  const db = await getDb();
  const now = new Date().toISOString();
  await db.runAsync(
    "INSERT INTO cached_routes (route_key, payload_json, updated_at_utc) VALUES (?, ?, ?) ON CONFLICT(route_key) DO UPDATE SET payload_json = excluded.payload_json, updated_at_utc = excluded.updated_at_utc",
    [routeKey, JSON.stringify(payload), now]
  );
}

export async function getLatestCachedRoute(): Promise<{ payload: any; updated_at_utc: string } | null> {
  const db = await getDb();
  const row = await db.getFirstAsync<{ payload_json: string; updated_at_utc: string }>(
    "SELECT payload_json, updated_at_utc FROM cached_routes ORDER BY updated_at_utc DESC LIMIT 1"
  );
  if (!row) return null;
  return { payload: JSON.parse(row.payload_json), updated_at_utc: row.updated_at_utc };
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
): Promise<{ payload: any; updated_at_utc: string } | null> {
  const db = await getDb();
  const row = await db.getFirstAsync<{ payload_json: string; updated_at_utc: string }>(
    "SELECT payload_json, updated_at_utc FROM cached_segments WHERE segment_id = ?",
    [segmentId]
  );
  if (!row) return null;
  return { payload: JSON.parse(row.payload_json), updated_at_utc: row.updated_at_utc };
}

export async function saveCachedHazards(cacheKey: string, payload: unknown): Promise<void> {
  const db = await getDb();
  const now = new Date().toISOString();
  await db.runAsync(
    "INSERT INTO cached_hazards (cache_key, payload_json, updated_at_utc) VALUES (?, ?, ?) ON CONFLICT(cache_key) DO UPDATE SET payload_json = excluded.payload_json, updated_at_utc = excluded.updated_at_utc",
    [cacheKey, JSON.stringify(payload), now]
  );
}

export async function getLatestCachedHazards(): Promise<{ payload: any; updated_at_utc: string } | null> {
  const db = await getDb();
  const row = await db.getFirstAsync<{ payload_json: string; updated_at_utc: string }>(
    "SELECT payload_json, updated_at_utc FROM cached_hazards ORDER BY updated_at_utc DESC LIMIT 1"
  );
  if (!row) return null;
  return { payload: JSON.parse(row.payload_json), updated_at_utc: row.updated_at_utc };
}

export interface QueuedHazardReport {
  local_id: string;
  payload: Record<string, any>;
  created_at_utc: string;
}

export async function enqueueOfflineReport(payload: Record<string, any>): Promise<QueuedHazardReport> {
  const db = await getDb();
  const localId = `offline-${Date.now()}-${Math.floor(Math.random() * 10000)}`;
  const now = new Date().toISOString();
  await db.runAsync(
    "INSERT INTO offline_report_queue (local_id, payload_json, created_at_utc) VALUES (?, ?, ?)",
    [localId, JSON.stringify(payload), now]
  );
  return { local_id: localId, payload, created_at_utc: now };
}

export async function listOfflineReports(): Promise<QueuedHazardReport[]> {
  const db = await getDb();
  const rows = await db.getAllAsync<{ local_id: string; payload_json: string; created_at_utc: string }>(
    "SELECT local_id, payload_json, created_at_utc FROM offline_report_queue ORDER BY created_at_utc DESC"
  );
  return rows.map((r) => ({
    local_id: r.local_id,
    payload: JSON.parse(r.payload_json),
    created_at_utc: r.created_at_utc,
  }));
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
