"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import type { LucideIcon } from "lucide-react";
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  Copy,
  Cpu,
  Lock,
  Map as MapIcon,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { DesktopShell } from "@/components/DesktopShell";
import { RiskBadge } from "@/components/RiskBadge";
import { SegmentProfileDrawer } from "@/components/SegmentProfileDrawer";
import { WebRiskMap } from "@/components/WebRiskMap";
import { useAuth } from "@/context/AuthContext";
import { webApi } from "@/lib/api";
import {
  createIdempotencyKey,
  getErrorMessage,
  type AdminAnalyticsOverview,
  type AuditLogItem,
  type HazardSummary,
  type RoadSegmentsGeoJson,
} from "@/lib/types";

type AdminTab = "queue" | "geography" | "analytics" | "ml";

const ADMIN_TABS: { id: AdminTab; label: string; Icon: LucideIcon }[] = [
  { id: "queue", label: "Hazard Verification Queue", Icon: ShieldCheck },
  { id: "geography", label: "Geographic Risk & Hotspots", Icon: MapIcon },
  { id: "analytics", label: "Freshness & Audit Trail", Icon: Activity },
  { id: "ml", label: "ML Model Performance & SHAP", Icon: Cpu },
];

export default function AdminDashboardPage() {
  const { user, loading: authLoading, vehicleCategory } = useAuth();
  const [tab, setTab] = useState<AdminTab>("queue");
  const [statusFilter, setStatusFilter] = useState("pending");
  const [queueSkip, setQueueSkip] = useState(0);
  const [queueTotal, setQueueTotal] = useState(0);
  const [queueHasMore, setQueueHasMore] = useState(false);

  const [queue, setQueue] = useState<HazardSummary[]>([]);
  const [geoHazards, setGeoHazards] = useState<HazardSummary[]>([]);
  const [segmentsGeoJson, setSegmentsGeoJson] = useState<RoadSegmentsGeoJson | null>(null);
  const [analytics, setAnalytics] = useState<AdminAnalyticsOverview | null>(null);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);
  const [reviewNotes, setReviewNotes] = useState<Record<string, string>>({});
  const [selectedSegmentId, setSelectedSegmentId] = useState<string | null>(null);
  const [loadingData, setLoadingData] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const isAdmin = user?.role === "authority_admin";

  const loadActiveTab = useCallback(async () => {
    if (!isAdmin) return;
    setLoadingData(true);
    setErrorMsg(null);
    try {
      // Summary KPIs are server-side aggregated cleanly
      const ovPromise = webApi.getAdminAnalytics();
      if (tab === "queue") {
        const [ovRes, qRes] = await Promise.all([
          ovPromise,
          webApi.getAdminReportQueue(statusFilter, queueSkip, 50),
        ]);
        setAnalytics(ovRes);
        setQueue(qRes.reports || []);
        setQueueTotal(qRes.total || 0);
        setQueueHasMore(Boolean(qRes.has_more));
      } else if (tab === "geography") {
        const [ovRes, allRes, segRes] = await Promise.all([
          ovPromise,
          webApi.getAdminReportQueue("all", 0, 100),
          webApi.getRoadSegments(12.9915, 80.2337, 15000),
        ]);
        setAnalytics(ovRes);
        setGeoHazards(allRes.reports || []);
        setSegmentsGeoJson(segRes);
      } else if (tab === "analytics") {
        const [ovRes, logRes] = await Promise.all([ovPromise, webApi.getAdminAuditLogs(0, 50)]);
        setAnalytics(ovRes);
        setAuditLogs(logRes.logs || []);
      } else {
        const ovRes = await ovPromise;
        setAnalytics(ovRes);
      }
    } catch (err: unknown) {
      setErrorMsg(getErrorMessage(err, "Failed to load authority administration data."));
    } finally {
      setLoadingData(false);
    }
  }, [isAdmin, queueSkip, statusFilter, tab]);

  useEffect(() => {
    if (!isAdmin) return;
    const t = setTimeout(() => {
      void loadActiveTab();
    }, 0);
    return () => clearTimeout(t);
  }, [isAdmin, loadActiveTab]);

  const handleReview = async (reportId: string, action: "verify" | "reject" | "resolve" | "mark_duplicate") => {
    setActionMsg(null);
    setErrorMsg(null);
    try {
      await webApi.reviewAdminReport(reportId, {
        action,
        notes: reviewNotes[reportId] || `Authority action: ${action}`,
        idempotency_key: createIdempotencyKey(`admin-${reportId}-${action}`),
      });
      setActionMsg(`Report ${reportId.slice(0, 8)} updated (${action}).`);
      await loadActiveTab();
    } catch (err: unknown) {
      setErrorMsg(getErrorMessage(err, "Failed to review report."));
    }
  };

  const categoryChartData = useMemo(() => {
    const byCat = analytics?.reports_summary?.by_category || {};
    return Object.entries(byCat).map(([k, v]) => ({
      category: k.replace(/_/g, " "),
      count: Number(v),
    }));
  }, [analytics]);

  const freshnessChartData = useMemo(() => {
    const f = analytics?.reports_summary?.freshness_buckets;
    return [
      { bucket: "< 24 hours", count: Number(f?.under_24h || 0) },
      { bucket: "1–7 days", count: Number(f?.["1_to_7_days"] || 0) },
      { bucket: "> 7 days", count: Number(f?.over_7_days || 0) },
    ];
  }, [analytics]);

  if (authLoading) {
    return (
      <DesktopShell title="Authority Administration Console">
        <div className="p-8 text-sm text-[#D8EFF0]">Checking authority credentials...</div>
      </DesktopShell>
    );
  }

  if (!isAdmin) {
    return (
      <DesktopShell title="Authority Administration Console" subtitle="Role-Based Access Control (RBAC)">
        <div className="mx-auto mt-16 max-w-lg space-y-4 rounded-3xl border border-[#C99BFA]/40 bg-[#0B2227] p-8 text-center">
          <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-[#C99BFA]/20 text-[#C99BFA]">
            <Lock className="h-7 w-7" />
          </div>
          <h2 className="font-display text-2xl font-bold text-[#F4F3E9]">Authority Access Required</h2>
          <p className="text-sm text-[#D8EFF0]">
            Only authenticated <span className="font-bold text-[#E6FF58]">authority_admin</span> accounts can verify
            hazard reports, inspect audit trails, or view regional safety analytics.
          </p>
          <div className="flex justify-center gap-3 pt-2">
            <Link
              href="/login"
              className="rounded-xl bg-[#E6FF58] px-5 py-2.5 text-sm font-extrabold text-[#102F36]"
            >
              Sign In as Authority
            </Link>
            <Link
              href="/dashboard"
              className="rounded-xl border border-[#235763] px-5 py-2.5 text-sm font-bold text-[#D8EFF0]"
            >
              Return to Map
            </Link>
          </div>
        </div>
      </DesktopShell>
    );
  }

  const byStatus = analytics?.reports_summary?.by_status || {};
  const coverage = analytics?.data_coverage;

  return (
    <DesktopShell
      title="Authority Administration Console"
      subtitle="Verify community hazards, monitor report freshness, audit coverage, and inspect honest ML evaluation"
    >
      <div className="space-y-6 p-6">
        {/* Top KPI Strip */}
        <div className="grid grid-cols-2 gap-4 md:grid-cols-6">
          {[
            { label: "Pending Review", val: byStatus.pending || 0, color: "text-[#D97706]" },
            { label: "Verified Hazards", val: byStatus.verified || 0, color: "text-[#DC2626]" },
            { label: "Resolved", val: byStatus.resolved || 0, color: "text-[#16A34A]" },
            { label: "OSM Road Segments", val: coverage?.road_segments_count || 0, color: "text-[#E6FF58]" },
            { label: "Registered Users", val: coverage?.registered_users_count || 0, color: "text-[#D8EFF0]" },
            { label: "Journeys Tracked", val: coverage?.recorded_journeys_count || 0, color: "text-[#C99BFA]" },
          ].map((kpi) => (
            <div key={kpi.label} className="rounded-2xl border border-[#235763] bg-[#0B2227] p-4">
              <p className="text-[11px] font-bold tracking-wider text-[#9EC0C4] uppercase">{kpi.label}</p>
              <p className={`font-mono-tabular mt-1 text-2xl font-bold ${kpi.color}`}>{kpi.val}</p>
            </div>
          ))}
        </div>

        {/* Navigation Tabs */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#235763] pb-3">
          <div className="flex flex-wrap gap-2">
            {ADMIN_TABS.map(({ id, label, Icon }) => (
              <button
                key={id}
                type="button"
                onClick={() => setTab(id)}
                className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-extrabold transition ${
                  tab === id
                    ? "bg-[#E6FF58] text-[#102F36]"
                    : "border border-[#235763] bg-[#0B2227] text-[#D8EFF0] hover:bg-[#17424C]"
                }`}
              >
                <Icon className="h-4 w-4" />
                {label}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={loadActiveTab}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#235763] bg-[#17424C] px-3.5 py-2 text-xs font-bold text-[#D8EFF0]"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loadingData ? "animate-spin" : ""}`} />
            Refresh Tab
          </button>
        </div>

        {errorMsg ? (
          <div className="flex items-center gap-2 rounded-xl border border-[#DC2626]/40 bg-[#DC2626]/15 px-4 py-3 text-xs font-semibold text-[#FCA5A5]">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        ) : null}

        {actionMsg ? (
          <div className="rounded-xl border border-[#E6FF58]/40 bg-[#17424C] px-4 py-2.5 text-xs font-bold text-[#E6FF58]">
            {actionMsg}
          </div>
        ) : null}

        {/* TAB 1: Verification Queue */}
        {tab === "queue" ? (
          <div className="space-y-4">
            <div className="flex flex-wrap gap-2">
              {["pending", "verified", "resolved", "rejected", "all"].map((st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => {
                    setQueueSkip(0);
                    setStatusFilter(st);
                  }}
                  className={`rounded-full px-3.5 py-1 text-xs font-bold uppercase ${
                    statusFilter === st
                      ? "bg-[#D8EFF0] text-[#102F36]"
                      : "border border-[#235763] bg-[#0B2227] text-[#9EC0C4]"
                  }`}
                >
                  {st}
                </button>
              ))}
            </div>

            <div className="overflow-x-auto rounded-2xl border border-[#235763] bg-[#0B2227]">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[#235763] bg-[#102F36] text-[11px] font-bold text-[#9EC0C4] uppercase">
                  <tr>
                    <th className="px-4 py-3">Category &amp; Status</th>
                    <th className="px-4 py-3">Description &amp; Location</th>
                    <th className="px-4 py-3">Freshness</th>
                    <th className="px-4 py-3">Confirmations</th>
                    <th className="px-4 py-3">Authority Review Notes &amp; Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#235763]">
                  {loadingData ? (
                    <tr>
                      <td colSpan={5} className="px-4 py-10 text-center text-[#9EC0C4]">
                        Loading hazard moderation queue...
                      </td>
                    </tr>
                  ) : queue.length === 0 ? (
                    <tr>
                      <td colSpan={5} className="px-4 py-10 text-center text-[#9EC0C4]">
                        No hazard reports in &ldquo;{statusFilter}&rdquo; queue.
                      </td>
                    </tr>
                  ) : (
                    queue.map((r) => (
                      <tr key={r.report_id} className="align-top hover:bg-[#102F36]/50">
                        <td className="space-y-1.5 px-4 py-3.5">
                          <p className="font-bold text-[#F4F3E9] capitalize">
                            {String(r.category).replace(/_/g, " ")}
                          </p>
                          <RiskBadge
                            tier={r.status === "verified" ? "HIGH" : r.status === "resolved" ? "LOW" : "MEDIUM"}
                            size="sm"
                          />
                          <p className="text-[10px] text-[#9EC0C4]">{r.trust_label}</p>
                        </td>
                        <td className="max-w-xs space-y-1 px-4 py-3.5">
                          <p className="text-[#F4F3E9]">{r.description}</p>
                          <p className="font-mono-tabular text-[11px] text-[#9EC0C4]">
                            {r.location?.coordinates?.[1]?.toFixed(4)}, {r.location?.coordinates?.[0]?.toFixed(4)}
                            {r.segment_id ? ` • ${r.segment_id}` : ""}
                          </p>
                        </td>
                        <td className="font-mono-tabular px-4 py-3.5 text-[#D8EFF0]">
                          {r.age_hours != null
                            ? `${r.age_hours}h (${r.freshness_status || "unknown"})`
                            : r.reported_at
                              ? new Date(r.reported_at).toLocaleDateString()
                              : "—"}
                        </td>
                        <td className="font-mono-tabular px-4 py-3.5 font-bold text-[#E6FF58]">
                          {r.confirmations_count}
                        </td>
                        <td className="space-y-2 px-4 py-3.5">
                          <input
                            value={reviewNotes[r.report_id] || ""}
                            onChange={(e) =>
                              setReviewNotes((prev) => ({ ...prev, [r.report_id]: e.target.value }))
                            }
                            placeholder="Optional verification / patrol note..."
                            className="w-full rounded-lg border border-[#235763] bg-[#102F36] px-2.5 py-1.5 text-xs text-[#F4F3E9]"
                          />
                          <div className="flex flex-wrap gap-1.5">
                            <button
                              type="button"
                              onClick={() => handleReview(r.report_id, "verify")}
                              className="inline-flex items-center gap-1 rounded-lg bg-[#16A34A] px-2.5 py-1 text-[11px] font-bold text-white"
                            >
                              <CheckCircle2 className="h-3 w-3" /> Verify
                            </button>
                            <button
                              type="button"
                              onClick={() => handleReview(r.report_id, "reject")}
                              className="inline-flex items-center gap-1 rounded-lg bg-[#DC2626] px-2.5 py-1 text-[11px] font-bold text-white"
                            >
                              <XCircle className="h-3 w-3" /> Reject
                            </button>
                            <button
                              type="button"
                              onClick={() => handleReview(r.report_id, "resolve")}
                              className="inline-flex items-center gap-1 rounded-lg border border-[#235763] bg-[#17424C] px-2.5 py-1 text-[11px] font-bold text-[#D8EFF0]"
                            >
                              Resolve
                            </button>
                            <button
                              type="button"
                              onClick={() => handleReview(r.report_id, "mark_duplicate")}
                              className="inline-flex items-center gap-1 rounded-lg border border-[#235763] px-2.5 py-1 text-[11px] font-bold text-[#9EC0C4]"
                            >
                              <Copy className="h-3 w-3" /> Duplicate
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>

            <div className="flex items-center justify-between text-xs text-[#9EC0C4]">
              <span>Showing {queue.length} of {queueTotal} items</span>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={queueSkip === 0 || loadingData}
                  onClick={() => setQueueSkip(Math.max(0, queueSkip - 50))}
                  className="rounded-lg border border-[#235763] bg-[#0B2227] px-3 py-1.5 disabled:opacity-40"
                >
                  Previous
                </button>
                <button
                  type="button"
                  disabled={!queueHasMore || loadingData}
                  onClick={() => setQueueSkip(queueSkip + 50)}
                  className="rounded-lg border border-[#235763] bg-[#0B2227] px-3 py-1.5 disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            </div>
          </div>
        ) : null}

        {/* TAB 2: Geography & Hotspots */}
        {tab === "geography" ? (
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <div className="h-[540px] overflow-hidden rounded-3xl border border-[#235763] lg:col-span-8">
              <WebRiskMap
                center={[80.2337, 12.9915]}
                zoom={11}
                roadSegmentsGeoJson={segmentsGeoJson}
                hazards={geoHazards}
                onSelectSegment={(sid) => setSelectedSegmentId(sid)}
              />
            </div>

            <div className="space-y-4 lg:col-span-4">
              {selectedSegmentId ? (
                <div className="h-[540px] overflow-hidden rounded-3xl border border-[#235763]">
                  <SegmentProfileDrawer
                    segmentId={selectedSegmentId}
                    vehicleCategory={vehicleCategory}
                    onClose={() => setSelectedSegmentId(null)}
                  />
                </div>
              ) : (
                <div className="space-y-4 rounded-3xl border border-[#235763] bg-[#0B2227] p-5">
                  <h3 className="font-display text-lg font-bold text-[#F4F3E9]">
                    Frequently Reported Segments
                  </h3>
                  {(analytics?.reports_summary?.top_reported_segments || []).length === 0 ? (
                    <p className="text-xs text-[#9EC0C4]">No segment-linked hotspots recorded yet.</p>
                  ) : (
                    <div className="space-y-2">
                      {analytics?.reports_summary?.top_reported_segments.map((item) => (
                        <button
                          key={item.segment_id}
                          type="button"
                          onClick={() => setSelectedSegmentId(item.segment_id)}
                          className="flex w-full items-center justify-between rounded-xl border border-[#235763] bg-[#102F36] px-3.5 py-2.5 text-left text-xs hover:border-[#E6FF58]"
                        >
                          <span className="font-mono-tabular font-bold text-[#D8EFF0]">{item.segment_id}</span>
                          <span className="rounded-full bg-[#DC2626]/20 px-2.5 py-0.5 font-bold text-[#FCA5A5]">
                            {item.reports_count} report(s)
                          </span>
                        </button>
                      ))}
                    </div>
                  )}
                  <p className="text-[11px] text-[#9EC0C4]">
                    Click any road segment on the map or hotspot list to open its live safety profile.
                  </p>
                </div>
              )}
            </div>
          </div>
        ) : null}

        {/* TAB 3: Freshness & Audit Trail */}
        {tab === "analytics" ? (
          <div className="space-y-6">
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              <div className="rounded-3xl border border-[#235763] bg-[#0B2227] p-5">
                <h3 className="font-display mb-4 text-base font-bold text-[#F4F3E9]">Reports by Category</h3>
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={categoryChartData}>
                      <CartesianGrid stroke="#235763" strokeDasharray="3 3" />
                      <XAxis dataKey="category" stroke="#9EC0C4" fontSize={10} />
                      <YAxis stroke="#9EC0C4" fontSize={11} />
                      <Tooltip contentStyle={{ backgroundColor: "#102F36", borderColor: "#235763" }} />
                      <Bar dataKey="count" fill="#E6FF58" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="rounded-3xl border border-[#235763] bg-[#0B2227] p-5">
                <h3 className="font-display mb-4 text-base font-bold text-[#F4F3E9]">Report Freshness Buckets</h3>
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={freshnessChartData}>
                      <CartesianGrid stroke="#235763" strokeDasharray="3 3" />
                      <XAxis dataKey="bucket" stroke="#9EC0C4" fontSize={11} />
                      <YAxis stroke="#9EC0C4" fontSize={11} />
                      <Tooltip contentStyle={{ backgroundColor: "#102F36", borderColor: "#235763" }} />
                      <Bar dataKey="count" fill="#D8EFF0" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>

            <div className="rounded-3xl border border-[#235763] bg-[#0B2227] p-5">
              <h3 className="font-display mb-3 text-base font-bold text-[#F4F3E9]">Immutable Audit Trail</h3>
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[#235763] text-[#9EC0C4] uppercase">
                  <tr>
                    <th className="py-2">Timestamp</th>
                    <th className="py-2">Action</th>
                    <th className="py-2">Entity</th>
                    <th className="py-2">Actor ID</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#235763]">
                  {auditLogs.map((l) => (
                    <tr key={l.log_id}>
                      <td className="py-2 text-[#9EC0C4]">{new Date(l.created_at).toLocaleString()}</td>
                      <td className="py-2 font-bold text-[#E6FF58]">{l.action}</td>
                      <td className="font-mono-tabular py-2">
                        {l.entity_type}:{String(l.entity_id).slice(0, 12)}
                      </td>
                      <td className="font-mono-tabular py-2 text-[#9EC0C4]">{String(l.actor_id).slice(0, 12)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : null}

        {/* TAB 4: ML Model Performance & SHAP */}
        {tab === "ml" ? (
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            {(analytics?.ml_models || []).map((model) => {
              const metrics = model.winner_test_metrics || {};
              const cm = metrics.confusion_matrix || [];
              const labels = metrics.confusion_matrix_labels || ["LOW", "MEDIUM", "HIGH"];
              const shapData = (model.shap_global_top15 || []).slice(0, 8).map((s) => ({
                feature: String(s.feature).replace(/^cat__|^num__/, "").replace(/_/g, " "),
                importance: Number(s.mean_abs_shap),
              }));

              return (
                <div key={model.version} className="space-y-4 rounded-3xl border border-[#C99BFA]/40 bg-[#0B2227] p-6">
                  <div>
                    <span className="rounded-full bg-[#C99BFA]/20 px-2.5 py-0.5 text-[10px] font-bold text-[#C99BFA] uppercase">
                      {model.is_auxiliary_cross_domain ? "Auxiliary Cross-Domain Benchmark" : "Experimental India-Native Advisory"}
                    </span>
                    <h3 className="font-display mt-2 text-lg font-bold text-[#F4F3E9]">
                      {model.version} ({model.algorithm})
                    </h3>
                    <p className="text-xs text-[#9EC0C4]">{model.dataset_name}</p>
                  </div>

                  <div className="grid grid-cols-3 gap-2 text-center sm:grid-cols-6">
                    {[
                      { k: "Accuracy", v: metrics.accuracy },
                      { k: "Macro F1", v: metrics.macro_f1 },
                      { k: "ROC-AUC", v: metrics.roc_auc_ovr_macro },
                      { k: "HIGH Recall", v: metrics.high_risk_recall },
                      { k: "ECE", v: metrics.top_label_ece },
                      { k: "Brier", v: metrics.brier_score_multiclass },
                    ].map((stat) => (
                      <div key={stat.k} className="rounded-xl border border-[#235763] bg-[#102F36] p-2">
                        <p className="text-[9px] text-[#9EC0C4] uppercase">{stat.k}</p>
                        <p className="font-mono-tabular mt-0.5 text-xs font-bold text-[#E6FF58]">
                          {stat.v != null ? Number(stat.v).toFixed(3) : "—"}
                        </p>
                      </div>
                    ))}
                  </div>

                  {metrics.fatal_false_negatives ? (
                    <p className="rounded-xl border border-[#DC2626]/30 bg-[#102F36] px-3 py-2 text-[11px] text-[#FCA5A5]">
                      Fatal Class Misses: {metrics.fatal_false_negatives.fatal_missed_total} /{" "}
                      {metrics.fatal_false_negatives.fatal_support} missed (
                      {(metrics.fatal_false_negatives.fatal_missed_rate * 100).toFixed(1)}% false-negative rate; gated off from autonomous safety scoring)
                    </p>
                  ) : null}

                  {cm.length === 3 ? (
                    <div>
                      <p className="mb-1.5 text-[11px] font-bold text-[#D8EFF0] uppercase">
                        Held-Out Temporal Test Confusion Matrix
                      </p>
                      <table className="w-full border border-[#235763] text-center text-xs">
                        <thead className="bg-[#102F36] text-[#9EC0C4]">
                          <tr>
                            <th className="p-1.5">True \ Pred</th>
                            {labels.map((l) => (
                              <th key={l} className="p-1.5">
                                {l}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody className="font-mono-tabular divide-y divide-[#235763]">
                          {cm.map((row, idx) => (
                            <tr key={idx}>
                              <td className="bg-[#102F36] p-1.5 font-bold">{labels[idx]}</td>
                              {row.map((val, cIdx) => (
                                <td key={cIdx} className="p-1.5">
                                  {val}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : null}

                  <div>
                    <p className="mb-2 text-[11px] font-bold text-[#C99BFA] uppercase">
                      Global SHAP Feature Importance (Top 8)
                    </p>
                    <div className="h-52">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={shapData} layout="vertical" margin={{ left: 20 }}>
                          <XAxis type="number" stroke="#9EC0C4" fontSize={10} />
                          <YAxis type="category" dataKey="feature" stroke="#D8EFF0" fontSize={10} width={135} />
                          <Tooltip contentStyle={{ backgroundColor: "#102F36", borderColor: "#235763" }} />
                          <Bar dataKey="importance" fill="#C99BFA" radius={[0, 6, 6, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        ) : null}
      </div>
    </DesktopShell>
  );
}
