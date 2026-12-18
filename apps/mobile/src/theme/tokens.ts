/**
 * SafeRoute AI Visual Design System Tokens
 * Brand identity is strictly distinct from semantic road-risk colors.
 */

export const COLORS = {
  // Brand Surfaces & Accents
  deepTeal: "#102F36",
  deepTealLight: "#17424C",
  deepTealBorder: "#235763",
  electricLime: "#E6FF58",
  electricLimeDark: "#CBE43B",
  icyBlue: "#D8EFF0",
  warmOffWhite: "#F4F3E9",
  mutedOlive: "#73784A",
  softLavender: "#C99BFA",

  // Text
  textOnDark: "#F4F3E9",
  textMutedOnDark: "#9EC0C4",
  textOnLight: "#102F36",
  textMutedOnLight: "#4A656B",

  // Semantic Risk Colors (NEVER use Electric Lime for risk)
  riskLow: "#16A34A",
  riskLowBg: "#DCFCE7",
  riskMedium: "#D97706",
  riskMediumBg: "#FEF3C7",
  riskHigh: "#DC2626",
  riskHighBg: "#FEE2E2",
  riskProhibited: "#991B1B",
  riskProhibitedBg: "#FEE2E2",
  riskUnknown: "#64748B",
  riskUnknownBg: "#E2E8F0",
} as const;

export type RiskTier = "LOW" | "MEDIUM" | "HIGH" | "PROHIBITED" | "UNKNOWN";

export const RISK_META: Record<
  RiskTier,
  {
    label: string;
    color: string;
    bg: string;
    icon: "shield-checkmark" | "warning" | "alert-circle" | "ban" | "help-circle";
  }
> = {
  LOW: {
    label: "LOW RISK",
    color: COLORS.riskLow,
    bg: COLORS.riskLowBg,
    icon: "shield-checkmark",
  },
  MEDIUM: {
    label: "MEDIUM RISK",
    color: COLORS.riskMedium,
    bg: COLORS.riskMediumBg,
    icon: "warning",
  },
  HIGH: {
    label: "HIGH RISK",
    color: COLORS.riskHigh,
    bg: COLORS.riskHighBg,
    icon: "alert-circle",
  },
  PROHIBITED: {
    label: "PROHIBITED",
    color: COLORS.riskProhibited,
    bg: COLORS.riskProhibitedBg,
    icon: "ban",
  },
  UNKNOWN: {
    label: "UNKNOWN DATA",
    color: COLORS.riskUnknown,
    bg: COLORS.riskUnknownBg,
    icon: "help-circle",
  },
};

export const RADII = {
  sm: 10,
  md: 16,
  lg: 22,
  pill: 999,
} as const;

export const SPACING = {
  xs: 6,
  sm: 10,
  md: 16,
  lg: 22,
  xl: 28,
} as const;
