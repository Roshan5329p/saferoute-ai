"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle, RefreshCw } from "lucide-react";
import { DesktopShell } from "@/components/DesktopShell";
import { RiskBadge } from "@/components/RiskBadge";
import { useAuth } from "@/context/AuthContext";
import { webApi } from "@/lib/api";

export default function ReportHistoryPage() {
  const { user } = useAuth();
  const [reports, setReports] = useState<any[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [mineOnly, setMineOnly] = useState(false);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await webApi.listReports({
        status: statusFilter || undefined,
        mine: mineOnly && Boolean(user),
      });
      setReports(res.reports || []);
    } catch {
      setReports([]);
    } finally {
      setLoading(false);
    }
  }, [mineOnly, statusFilter, user]);

  useEffect(() => {
    load();
  }, [load]);

  const handleResolve = async (reportId: string) => {
    try {
      await webApi.resolveReport(reportId);
      await load();
    } catch {
      // Handled via table state
    }
  };

  return (
    <DesktopShell
      title="Community Hazard Report History"
      subtitle="Transparent ledger separating verified hazards from pending unverified community reports"
    >
      <div className="p-8 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-[#235763] bg-[#0B2227] p-4">
          <div className="flex items-center gap-3">
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-xl border border-[#235763] bg-[#102F36] px-3 py-2 text-xs font-bold text-[#F4F3E9]"
            >
              <option value="">All Statuses</option>
              <option value="pending">Pending (Unverified)</option>
              <option value="verified">Verified</option>
              <option value="resolved">Resolved</option>
              <option value="rejected">Rejected</option>
            </select>

            {user ? (
              <label className="flex items-center gap-2 text-xs font-bold text-[#D8EFF0]">
                <input
                  type="checkbox"
                  checked={mineOnly}
                  onChange={(e) => setMineOnly(e.target.checked)}
                  className="accent-[#E6FF58]"
                />
                My Reports Only
              </label>
            ) : null}
          </div>

          <button
            type="button"
            onClick={load}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#235763] bg-[#17424C] px-3.5 py-2 text-xs font-bold text-[#D8EFF0] hover:bg-[#235763]"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>

        <div className="overflow-hidden rounded-2xl border border-[#235763] bg-[#0B2227]">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-[#235763] bg-[#102F36] text-[11px] font-bold tracking-wider text-[#9EC0C4] uppercase">
              <tr>
                <th className="px-4 py-3">Category</th>
                <th className="px-4 py-3">Description</th>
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
                    <td className="px-4 py-3 font-bold capitalize text-[#D8EFF0]">
                      {String(r.category).replace(/_/g, " ")}
                    </td>
                    <td className="max-w-md px-4 py-3 text-xs text-[#F4F3E9]">{r.description}</td>
                    <td className="px-4 py-3">
                      <RiskBadge
                        tier={r.status === "verified" ? "HIGH" : r.status === "resolved" ? "LOW" : "MEDIUM"}
                        size="sm"
                      />
                      <p className="mt-1 text-[10px] text-[#9EC0C4]">{r.trust_label}</p>
                    </td>
                    <td className="font-mono-tabular px-4 py-3 text-xs font-bold">{r.confirmations_count}</td>
                    <td className="px-4 py-3 text-xs text-[#9EC0C4]">
                      {new Date(r.reported_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-3 text-right">
                      {user && (r.status === "pending" || r.status === "verified") && r.user_id === user.user_id ? (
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
      </div>
    </DesktopShell>
  );
}
