import Link from "next/link";
import {
  Activity,
  ArrowRight,
  Bike,
  Bus,
  Car,
  Compass,
  Cpu,
  MapPin,
  ShieldCheck,
  Smartphone,
} from "lucide-react";

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-[#102F36] text-[#F4F3E9]">
      {/* Top Navbar */}
      <header className="border-b border-[#235763] bg-[#102F36]/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#E6FF58] text-[#102F36]">
              <Compass className="h-5 w-5 stroke-[2.5]" />
            </div>
            <div>
              <span className="font-display text-xl font-bold tracking-tight">SAFEROUTE AI</span>
              <span className="ml-2.5 hidden rounded-full border border-[#235763] px-2.5 py-0.5 text-[10px] font-bold tracking-widest text-[#D8EFF0] uppercase sm:inline-block">
                IITM Road Safety Hackathon
              </span>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <Link
              href="/login"
              className="rounded-xl border border-[#235763] px-4 py-2 text-sm font-semibold text-[#D8EFF0] hover:bg-[#17424C]"
            >
              Sign In
            </Link>
            <Link
              href="/register"
              className="rounded-xl bg-[#E6FF58] px-4 py-2 text-sm font-bold text-[#102F36] hover:bg-[#CBE43B]"
            >
              Get Started
            </Link>
          </div>
        </div>
      </header>

      {/* Editorial Hero Section */}
      <section className="topo-bg border-b border-[#235763]">
        <div className="mx-auto grid max-w-7xl grid-cols-1 gap-10 px-6 py-20 lg:grid-cols-12 lg:items-center">
          <div className="space-y-6 lg:col-span-7">
            <div className="inline-flex items-center gap-2 rounded-full border border-[#73784A] bg-[#17424C] px-3.5 py-1.5 text-xs font-bold tracking-wider text-[#E6FF58] uppercase">
              <ShieldCheck className="h-4 w-4" />
              Safer Speeds on Rural Roads &amp; Highways
            </div>

            <h1 className="font-display text-5xl font-bold leading-[1.04] tracking-tight text-[#F4F3E9] sm:text-6xl">
              Predict the Risk. <br />
              <span className="text-[#E6FF58]">Navigate Safer.</span> <br />
              Protect Every Journey.
            </h1>

            <p className="max-w-2xl text-base leading-relaxed text-[#D8EFF0]">
              Conventional navigation apps optimize only for distance and travel time. SafeRoute AI adds a
              dedicated <strong className="text-[#F4F3E9]">road-safety intelligence layer</strong> — scoring
              individual road segments using explainable machine learning, OpenStreetMap curve &amp; bridge
              geometry, live Open-Meteo weather, and vehicle-specific physics.
            </p>

            <div className="flex flex-wrap items-center gap-4 pt-2">
              <Link
                href="/dashboard"
                className="inline-flex items-center gap-2 rounded-2xl bg-[#E6FF58] px-6 py-3.5 text-sm font-extrabold text-[#102F36] transition hover:bg-[#CBE43B]"
              >
                Open Route &amp; Risk Planner
                <ArrowRight className="h-4 w-4" />
              </Link>
              <Link
                href="/register"
                className="inline-flex items-center gap-2 rounded-2xl border border-[#235763] bg-[#17424C] px-6 py-3.5 text-sm font-bold text-[#F4F3E9] hover:bg-[#235763]"
              >
                Create Rider Account
              </Link>
            </div>
          </div>

          {/* Right Visual Telemetry Card */}
          <div className="lg:col-span-5">
            <div className="rounded-3xl border border-[#235763] bg-[#0B2227] p-6 shadow-2xl space-y-5">
              <div className="flex items-center justify-between border-b border-[#235763] pb-4">
                <div>
                  <p className="text-[11px] font-bold tracking-widest text-[#E6FF58] uppercase">
                    Live Intelligence Preview
                  </p>
                  <p className="font-display text-lg font-bold">NH-45 &amp; OMR Tamil Nadu Corridors</p>
                </div>
                <span className="rounded-full bg-[#16A34A]/20 px-3 py-1 text-[11px] font-bold text-[#16A34A]">
                  7,889 OSM Segments
                </span>
              </div>

              <div className="space-y-3 text-sm">
                <div className="flex items-center justify-between rounded-2xl bg-[#102F36] p-3.5 border border-[#235763]">
                  <div className="flex items-center gap-3">
                    <span className="h-3 w-3 rounded-full bg-[#DC2626]" />
                    <div>
                      <p className="font-bold">Sharp Rural Bend + Wet Surface</p>
                      <p className="text-xs text-[#9EC0C4]">NHAI ML + OSM Curvature + Open-Meteo</p>
                    </div>
                  </div>
                  <span className="font-mono-tabular text-xs font-bold text-[#DC2626]">HIGH RISK</span>
                </div>

                <div className="flex items-center justify-between rounded-2xl bg-[#102F36] p-3.5 border border-[#235763]">
                  <div className="flex items-center gap-3">
                    <span className="h-3 w-3 rounded-full bg-[#D97706]" />
                    <div>
                      <p className="font-bold">Unverified Pothole Report</p>
                      <p className="text-xs text-[#9EC0C4]">Clearly flagged pending authority review</p>
                    </div>
                  </div>
                  <span className="font-mono-tabular text-xs font-bold text-[#D97706]">ADVISORY</span>
                </div>

                <div className="flex items-center justify-between rounded-2xl bg-[#102F36] p-3.5 border border-[#235763]">
                  <div className="flex items-center gap-3">
                    <span className="h-3 w-3 rounded-full bg-[#64748B]" />
                    <div>
                      <p className="font-bold">Sparse Rural Track</p>
                      <p className="text-xs text-[#9EC0C4]">Never mislabelled as Low Risk</p>
                    </div>
                  </div>
                  <span className="font-mono-tabular text-xs font-bold text-[#9EC0C4]">UNKNOWN</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Multi-Vehicle Support */}
      <section className="mx-auto max-w-7xl px-6 py-16">
        <div className="mb-10 flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-xs font-bold tracking-widest text-[#E6FF58] uppercase">Multi-Vehicle Physics</p>
            <h2 className="font-display mt-1 text-3xl font-bold">One Road Network. Vehicle-Specific Safety.</h2>
          </div>
          <p className="max-w-md text-sm text-[#D8EFF0]">
            The same road segment carries vastly different hazards depending on what you ride or drive.
          </p>
        </div>

        <div className="grid grid-cols-1 gap-6 md:grid-cols-3">
          <div className="rounded-3xl bg-[#F4F3E9] p-6 text-[#102F36]">
            <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-[#102F36] text-[#E6FF58]">
              <Bike className="h-6 w-6" />
            </div>
            <h3 className="font-display text-xl font-bold">Two-Wheelers</h3>
            <p className="mt-2 text-sm leading-relaxed text-[#4A656B]">
              Detects potholes, loose gravel, oil spills, wet curves, unlit stretches, and sudden pavement transitions
              that threaten rider stability.
            </p>
          </div>

          <div className="rounded-3xl bg-[#D8EFF0] p-6 text-[#102F36]">
            <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-[#102F36] text-[#E6FF58]">
              <Car className="h-6 w-6" />
            </div>
            <h3 className="font-display text-xl font-bold">Cars &amp; SUVs</h3>
            <p className="mt-2 text-sm leading-relaxed text-[#4A656B]">
              Evaluates curve approach risk, fog/visibility drops, high-junction rural highways, waterlogging, and
              narrow carriageways.
            </p>
          </div>

          <div className="rounded-3xl border border-[#235763] bg-[#17424C] p-6 text-[#F4F3E9]">
            <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-[#E6FF58] text-[#102F36]">
              <Bus className="h-6 w-6" />
            </div>
            <h3 className="font-display text-xl font-bold">Heavy Vehicles</h3>
            <p className="mt-2 text-sm leading-relaxed text-[#D8EFF0]">
              Enforces vehicle height, weight, width, and access restrictions during compliant route selection, flagging narrow
              bridges and restricted corridors before departure.
            </p>
          </div>
        </div>
      </section>

      {/* Architecture Highlights */}
      <section className="border-t border-[#235763] bg-[#0B2227] py-16">
        <div className="mx-auto grid max-w-7xl grid-cols-1 gap-6 px-6 md:grid-cols-3">
          <div className="rounded-2xl border border-[#235763] bg-[#102F36] p-6">
            <Cpu className="h-6 w-6 text-[#C99BFA]" />
            <h3 className="font-display mt-3 text-lg font-bold">Experimental Severity Advisory ML</h3>
            <p className="mt-2 text-sm text-[#D8EFF0]">
              Evaluated on deduplicated NHAI highway records + cross-domain UK STATS19 benchmarks with calibration, OOD
              flags, SHAP explanations, and insufficient-data gates — advisory support alongside deterministic geometry rules.
            </p>
          </div>

          <div className="rounded-2xl border border-[#235763] bg-[#102F36] p-6">
            <Activity className="h-6 w-6 text-[#E6FF58]" />
            <h3 className="font-display mt-3 text-lg font-bold">Anti-Dilution Route Scoring</h3>
            <p className="mt-2 text-sm text-[#D8EFF0]">
              Never hides a dangerous 300m curve inside a 20 km average. Compares alternatives on distance, time,
              and high-risk segment exposure.
            </p>
          </div>

          <div className="rounded-2xl border border-[#235763] bg-[#102F36] p-6">
            <Smartphone className="h-6 w-6 text-[#D8EFF0]" />
            <h3 className="font-display mt-3 text-lg font-bold">Mobile, Web &amp; Authority Suite</h3>
            <p className="mt-2 text-sm text-[#D8EFF0]">
              Android app with hands-free voice alerts &amp; SQLite offline cache (with explicit stale/offline states),
              desktop planner, and RBAC authority portal powered by one shared backend.
            </p>
          </div>
        </div>

        <div className="mx-auto mt-10 flex max-w-7xl flex-wrap items-center justify-between gap-4 px-6 text-xs text-[#9EC0C4]">
          <span className="flex items-center gap-1.5">
            <MapPin className="h-3.5 w-3.5 text-[#E6FF58]" />
            OpenStreetMap • MapLibre GL • Open-Meteo • MongoDB Geospatial
          </span>
          <span>SafeRoute AI — Predict the Risk. Navigate Safer. Protect Every Journey.</span>
        </div>
      </section>
    </div>
  );
}
