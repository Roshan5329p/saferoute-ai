import assert from "node:assert/strict";
import test from "node:test";
import {
  computeAdaptiveTrackingProfile,
  evaluateNavigationHealth,
  haversineDistanceM,
} from "../services/navigationState.ts";
import {
  OFFLINE_CACHE_TTL_MS,
  isCacheStale,
  runIdempotentReportSync,
} from "../storage/offlineSync.ts";

test("adaptive tracking adjusts intervals by speed, background state, and battery", () => {
  const highway = computeAdaptiveTrackingProfile({
    speedKmh: 72,
    isBackground: false,
    isLowBattery: false,
    hasActiveRoute: true,
  });
  assert.equal(highway.accuracyMode, "high");
  assert.equal(highway.timeIntervalMs, 4000);

  const bgProfile = computeAdaptiveTrackingProfile({
    speedKmh: 25,
    isBackground: true,
    isLowBattery: false,
    hasActiveRoute: true,
  });
  assert.equal(bgProfile.accuracyMode, "balanced");
  assert.equal(bgProfile.timeIntervalMs, 12000);

  const lowBat = computeAdaptiveTrackingProfile({
    speedKmh: 60,
    isBackground: false,
    isLowBattery: true,
    hasActiveRoute: true,
  });
  assert.equal(lowBat.accuracyMode, "low_power");
  assert.equal(lowBat.distanceIntervalM, 120);
});

test("navigation health flags permission revocation, GPS loss, and offline degraded states", () => {
  const now = 1_700_000_100_000;
  const revoked = evaluateNavigationHealth({
    fgPermission: "denied",
    bgEnabled: false,
    lastFixTimestampMs: null,
    nowMs: now,
    isBackendOffline: false,
  });
  assert.equal(revoked.isDegraded, true);
  assert.ok(revoked.reasons.includes("GPS_PERMISSION_REVOKED"));

  const gpsLost = evaluateNavigationHealth({
    fgPermission: "granted",
    bgEnabled: true,
    lastFixTimestampMs: now - 40_000,
    nowMs: now,
    isBackendOffline: false,
  });
  assert.equal(gpsLost.isDegraded, true);
  assert.ok(gpsLost.reasons.includes("GPS_SIGNAL_LOST"));

  const d = haversineDistanceM(12.9915, 80.2337, 12.9924, 80.2337);
  assert.ok(d > 95 && d < 105);
});

test("offline cache TTL detects stale data and idempotent sync handles retries and 4xx conflicts", async () => {
  const now = 1_700_000_000_000;
  const freshIso = new Date(now - 60_000).toISOString();
  const staleIso = new Date(now - OFFLINE_CACHE_TTL_MS.hazards - 5_000).toISOString();
  assert.equal(isCacheStale(freshIso, OFFLINE_CACHE_TTL_MS.hazards, now), false);
  assert.equal(isCacheStale(staleIso, OFFLINE_CACHE_TTL_MS.hazards, now), true);

  const submittedIds = [];
  const removed = [];
  const failed = [];

  const queue = [
    { local_id: "q-bad", payload: { category: "pothole" }, created_at_utc: freshIso },
    { local_id: "q-good", payload: { category: "pothole" }, created_at_utc: freshIso },
    { local_id: "q-net", payload: { category: "other" }, created_at_utc: freshIso },
  ];

  const result = await runIdempotentReportSync(queue, {
    submitReport: async (payload) => {
      submittedIds.push(payload.client_report_id);
      if (payload.client_report_id === "q-bad") {
        const err = new Error("Validation error");
        err.status = 422;
        throw err;
      }
      if (payload.client_report_id === "q-net") {
        throw new Error("Network timeout");
      }
      return { ok: true };
    },
    removeOfflineReport: async (id) => {
      removed.push(id);
    },
    markReportAttemptFailure: async (id, msg, permanent) => {
      failed.push({ id, msg, permanent });
    },
  });

  assert.deepEqual(submittedIds, ["q-bad", "q-good", "q-net"]);
  assert.deepEqual(removed, ["q-good"]);
  assert.equal(result.syncedCount, 1);
  assert.equal(result.permanentFailureCount, 1);
  assert.equal(result.abortedByNetwork, true);
  assert.equal(failed[0].id, "q-bad");
  assert.equal(failed[0].permanent, true);
  assert.equal(failed[1].id, "q-net");
  assert.equal(failed[1].permanent, false);
});
