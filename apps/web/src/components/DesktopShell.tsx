"use client";

import React, { useSyncExternalStore } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { LucideIcon } from "lucide-react";
import {
  AlertTriangle,
  Bike,
  Bus,
  Car,
  ClipboardList,
  Compass,
  LogIn,
  LogOut,
  Map,
  ShieldAlert,
  User,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { getApiConfigStatus, VehicleCategory } from "@/lib/api";

const VEHICLE_SWITCHERS: { id: VehicleCategory; label: string; Icon: LucideIcon }[] = [
  { id: "two_wheeler", label: "2W", Icon: Bike },
  { id: "car", label: "Car", Icon: Car },
  { id: "heavy_vehicle", label: "HGV", Icon: Bus },
];

const NAV_ITEMS = [
  { href: "/dashboard", label: "Route & Risk Map", icon: Map },
  { href: "/reports/new", label: "Report Hazard", icon: AlertTriangle },
  { href: "/reports/history", label: "Report History", icon: ClipboardList },
  { href: "/profile", label: "Vehicle & Profile", icon: User },
];

const noopSubscribe = () => () => {};

export function DesktopShell({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: string;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const { user, vehicleCategory, setVehicleCategory, signOut } = useAuth();
  const apiNotice = useSyncExternalStore(
    noopSubscribe,
    () => getApiConfigStatus().reason,
    () => null
  );

  return (
    <div className="flex min-h-screen bg-[#102F36] text-[#F4F3E9]">
      {/* Left Navigation Rail */}
      <aside className="flex w-64 shrink-0 flex-col justify-between border-r border-[#235763] bg-[#0B2227] p-5">
        <div className="space-y-8">
          <Link href="/" className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#E6FF58] text-[#102F36]">
              <Compass className="h-5 w-5 stroke-[2.5]" />
            </div>
            <div>
              <p className="font-display text-lg font-bold tracking-tight text-[#F4F3E9]">SAFEROUTE AI</p>
              <p className="text-[10px] font-semibold tracking-widest text-[#D8EFF0] uppercase">
                Road Safety Intel
              </p>
            </div>
          </Link>

          <nav className="space-y-1.5">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const active = pathname === item.href || pathname.startsWith(item.href + "/");
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-semibold transition ${
                    active
                      ? "bg-[#E6FF58] text-[#102F36]"
                      : "text-[#D8EFF0] hover:bg-[#17424C] hover:text-[#F4F3E9]"
                  }`}
                >
                  <Icon className="h-4 w-4" />
                  {item.label}
                </Link>
              );
            })}

            {user?.role === "authority_admin" ? (
              <Link
                href="/admin"
                className={`mt-4 flex items-center gap-3 rounded-xl border border-[#C99BFA]/40 px-3.5 py-2.5 text-sm font-semibold transition ${
                  pathname.startsWith("/admin")
                    ? "bg-[#C99BFA] text-[#102F36]"
                    : "text-[#C99BFA] hover:bg-[#17424C]"
                }`}
              >
                <ShieldAlert className="h-4 w-4" />
                Authority Console
              </Link>
            ) : null}
          </nav>

          {/* Quick Vehicle Switcher */}
          <div className="rounded-2xl border border-[#235763] bg-[#102F36] p-3.5">
            <p className="mb-2 text-[11px] font-bold tracking-wider text-[#9EC0C4] uppercase">
              Active Vehicle Mode
            </p>
            <div className="grid grid-cols-3 gap-1.5">
              {VEHICLE_SWITCHERS.map(({ id, label, Icon }) => {
                const selected = vehicleCategory === id;
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setVehicleCategory(id)}
                    className={`flex flex-col items-center gap-1 rounded-lg py-2 text-[11px] font-bold transition ${
                      selected
                        ? "bg-[#E6FF58] text-[#102F36]"
                        : "bg-[#17424C] text-[#D8EFF0] hover:bg-[#235763]"
                    }`}
                  >
                    <Icon className="h-4 w-4" />
                    {label}
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {/* Bottom User Card */}
        <div className="border-t border-[#235763] pt-4">
          {user ? (
            <div className="flex items-center justify-between gap-2">
              <div className="min-w-0">
                <p className="truncate text-sm font-bold text-[#F4F3E9]">{user.full_name}</p>
                <p className="truncate text-xs text-[#9EC0C4]">{user.role}</p>
              </div>
              <button
                type="button"
                onClick={signOut}
                title="Sign Out"
                className="rounded-lg border border-[#235763] p-2 text-[#D8EFF0] hover:bg-[#17424C]"
              >
                <LogOut className="h-4 w-4" />
              </button>
            </div>
          ) : (
            <Link
              href="/login"
              className="flex items-center justify-center gap-2 rounded-xl bg-[#17424C] px-4 py-2.5 text-sm font-bold text-[#E6FF58] hover:bg-[#235763]"
            >
              <LogIn className="h-4 w-4" />
              Sign In / Register
            </Link>
          )}
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between border-b border-[#235763] bg-[#102F36]/95 px-6 py-3.5">
          <div>
            <h1 className="font-display text-xl font-bold tracking-tight text-[#F4F3E9]">{title}</h1>
            {subtitle ? <p className="text-xs text-[#9EC0C4]">{subtitle}</p> : null}
          </div>
          <div className="flex items-center gap-3 text-xs">
            <span className="rounded-full bg-[#D8EFF0] px-3 py-1 font-bold text-[#102F36]">
              Vehicle: {vehicleCategory.replace("_", " ").toUpperCase()}
            </span>
          </div>
        </header>
        {apiNotice ? (
          <div className="border-b border-amber-500/40 bg-amber-950/80 px-6 py-2.5 text-xs font-medium text-amber-200">
            <strong className="font-bold">HTTPS Backend Required:</strong> {apiNotice}
          </div>
        ) : null}
        <main className="min-h-0 flex-1">{children}</main>
      </div>
    </div>
  );
}
