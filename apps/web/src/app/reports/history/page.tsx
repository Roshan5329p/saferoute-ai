"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AlertCircle, CheckCircle, RefreshCw } from "lucide-react";
import { DesktopShell } from "@/components/DesktopShell";
import { RiskBadge } from "@/components/RiskBadge";
import { useAuth } from "@/context/AuthContext";
import { webApi } from "@/lib/api";
import { getErrorMessage, type HazardSummary } from "@/lib/types";

export default function ReportHistoryPage() {
  const { user } = useAuth();
  const [reports, setReports] = useState<HazardSummary[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [mineOnly, setMineOnly] = useState(false);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [skip, setSkip] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [total, setTotal] = useState(0);

  const load = useCallback(
    async (pageSkip: number = skip) => {
      setLoading(true);
      setErrorMsg(null);
      try {
        const res = await webApi.listReports({
          status: statusFilter || undefined,
          mine: mineOnly && Boolean(user),
          skip: pageSkip,
          limit: 50,
        });
        setReports(res.reports || []);
        setHasMore(Boolean(res.has_more));
        setTotal(res.total || 0);
      } catch (err: unknown) {
        setReports([]);
        setErrorMsg(getErrorMessage(err, "Failed to load hazard reports."));
      } finally {
        setLoading(false);
      }
    },
    [mineOnly, skip, statusFilter, user]
  );

  useEffect(() => {
    const t = setTimeout(() => {
      void load(skip);
    }, 0);
    return () => clearTimeout(t);
  }, [load, skip]);

  const handleResolve = async (reportId: string) => {
    setErrorMsg(null);
    try {
      await webApi.resolveReport(reportId);
      await load(skip);
    } catch (err: unknown) {
      setErrorMsg(getErrorMessage(err, "Could not resolve hazard report."));
    }
  };

  return (
    <DesktopShell
      title="Community Hazard Report History"
      subtitle="Privacy-separated public safety ledger and private user report history"
    >
      <div className="space-y-5 p-8">
        <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-[#235763] bg-[#0B2227] p-4">
          <div className="flex items-center gap-3">
            <select
              value={statusFilter}
              onChange={(e) => {
                setSkip(0);
                setStatusFilter(e.target.value);
              }}
              className="rounded-xl border border-[#235763] bg-[#102F36] px-3 py-2 text-xs font-bold text-[#F4F3E9]"
            >
              <option value="">Active Public Statuses</option>
              <option value="pending">Pending (Unverified)</option>
              <option value="verified">Verified</option>
              <option value="resolved">Resolved</option>
              {mineOnly ? <option value="rejected">Rejected (Mine)</option> : null}
            </select>

            {user ? (
              <label className="flex items-center gap-2 text-xs font-bold text-[#D8EFF0]">
                <input
                  type="checkbox"
                  checked={mineOnly}
                  onChange={(e) => {
                    setSkip(0);
                    setMineOnly(e.target.checked);
                  }}
                  className="accent-[#E6FF58]"
                />
                My Private Reports Only
              </label>
            ) : null}
          </div>

          <button
            type="button"
            onClick={() => load(skip)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#235763] bg-[#17424C] px-3.5 py-2 text-xs font-bold text-[#D8EFF0] hover:bg-[#235763]"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>

        {errorMsg ? (
          <div className="flex items-center gap-2 rounded-xl border border-[#DC2626]/40 bg-[#DC2626]/15 px-4 py-3 text-xs font-semibold text-[#FCA5A5]">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        ) : null}

        <div className="overflow-hidden rounded-2xl border border-[#235763] bg-[#0B2227]">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-[#235763] bg-[#102F36] text-[11px] font-bold tracking-wider text-[#9EC0C4] uppercase">
              <tr>
                <th className="px-4 py-3">Category</th>
                <th className="px-4 py-3">{mineOnly ? "My Description" : "Public Summary & Freshness"}</th>
                <th className="px-4 py-3">Trust Status</th>
                <th className="px-4 py-3">Confirmations</th>
                <th className="px-4 py-3">Reported At</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#235763]">
              {loading ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-xs text-[#9EC0C4]">
                    Loading reports...
                  </td>
                </tr>
              ) : reports.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-xs text-[#9EC0C4]">
                    No hazard reports found matching your filter.
                  </td>
                </tr>
              ) : (
                reports.map((r) => (
                  <tr key={r.report_id} className="hover:bg-[#102F36]/70">
                    <td className="px-4 py-3 font-bold text-[#D8EFF0] capitalize">
                      {String(r.category).replace(/_/g, " ")}
                    </td>
                    <td className="max-w-md px-4 py-3 text-xs text-[#F4F3E9]">
                      {r.description || `Approx location (~11m) • Freshness: ${r.freshness_status || "unknown"}`}
                    </td>
                    <td className="px-4 py-3">
                      <RiskBadge
                        tier={r.status === "verified" ? "HIGH" : r.status === "resolved" ? "LOW" : "MEDIUM"}
                        size="sm"
                      />
                      <p className="mt-1 text-[10px] text-[#9EC0C4]">{r.trust_label}</p>
                    </td>
                    <td className="font-mono-tabular px-4 py-3 text-xs font-bold">{r.confirmations_count}</td>
                    <td className="px-4 py-3 text-xs text-[#9EC0C4]">
                      {r.reported_at ? new Date(r.reported_at).toLocaleString() : "—"}
                    </td>
                    <td className="px-4 py-3 text-right">
                      {r.can_resolve ? (
                        <button
                          type="button"
                          onClick={() => handleResolve(r.report_id)}
                          className="inline-flex items-center gap-1 rounded-lg border border-[#16A34A]/50 px-2.5 py-1 text-xs font-bold text-[#86EFAC] hover:bg-[#16A34A]/20"
                        >
                          <CheckCircle className="h-3.5 w-3.5" />
                          Resolve
                        </button>
                      ) : (
                        <span className="text-xs text-[#64748B]">—</span>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div className="flex items-center justify-between text-xs text-[#9EC0C4]">
          <span>Showing {reports.length} of {total} report(s)</span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={skip === 0 || loading}
              onClick={() => setSkip(Math.max(0, skip - 50))}
              className="rounded-lg border border-[#235763] bg-[#0B2227] px-3 py-1.5 disabled:opacity-40"
            >
              Previous
            </button>
            <button
              type="button"
              disabled={!hasMore || loading}
              onClick={() => setSkip(skip + 50)}
              className="rounded-lg border border-[#235763] bg-[#0B2227] px-3 py-1.5 disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      </div>
    </DesktopShell>
  );
}
