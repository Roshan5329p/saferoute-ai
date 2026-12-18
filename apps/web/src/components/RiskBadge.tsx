"use client";

import React from "react";
import { AlertTriangle, Ban, HelpCircle, OctagonAlert, ShieldCheck } from "lucide-react";

export type RiskBadgeTier = "LOW" | "MEDIUM" | "HIGH" | "PROHIBITED" | "UNKNOWN";

export function RiskBadge({ tier, size = "md" }: { tier: string; size?: "sm" | "md" }) {
  const norm: RiskBadgeTier =
    tier === "LOW" || tier === "MEDIUM" || tier === "HIGH" || tier === "PROHIBITED" ? tier : "UNKNOWN";

  const config = {
    LOW: {
      label: "LOW RISK",
      classes: "bg-[#DCFCE7] text-[#16A34A] border-[#16A34A]/40",
      Icon: ShieldCheck,
    },
    MEDIUM: {
      label: "MEDIUM RISK",
      classes: "bg-[#FEF3C7] text-[#D97706] border-[#D97706]/40",
      Icon: AlertTriangle,
    },
    HIGH: {
      label: "HIGH RISK",
      classes: "bg-[#FEE2E2] text-[#DC2626] border-[#DC2626]/40",
      Icon: OctagonAlert,
    },
    PROHIBITED: {
      label: "PROHIBITED",
      classes: "bg-[#7F1D1D] text-[#FEE2E2] border-[#DC2626]/80",
      Icon: Ban,
    },
    UNKNOWN: {
      label: "UNKNOWN DATA",
      classes: "bg-[#E2E8F0] text-[#475569] border-[#64748B]/40",
      Icon: HelpCircle,
    },
  }[norm];

  const Icon = config.Icon;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border font-bold tracking-wider uppercase ${
        size === "sm" ? "px-2.5 py-0.5 text-[10px]" : "px-3 py-1 text-[11px]"
      } ${config.classes}`}
    >
      <Icon className={size === "sm" ? "h-3 w-3" : "h-3.5 w-3.5"} />
      {config.label}
    </span>
  );
}
