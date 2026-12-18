"use client";

import React, { useState } from "react";
import Link from "next/link";
import { AlertTriangle, CheckCircle2, Crosshair, MapPin, Send } from "lucide-react";
import { DesktopShell } from "@/components/DesktopShell";
import { useAuth } from "@/context/AuthContext";
import { webApi } from "@/lib/api";
import { getErrorMessage } from "@/lib/types";

const CATEGORIES = [
  "pothole",
  "damaged_road",
  "loose_gravel",
  "waterlogging",
  "flooding",
  "oil_spill",
  "fallen_tree",
  "road_obstruction",
  "poor_lighting",
  "dangerous_curve",
  "other",
];

export default function NewReportPage() {
  const { user } = useAuth();
  const [category, setCategory] = useState("pothole");
  const [lat, setLat] = useState("");
  const [lon, setLon] = useState("");
  const [description, setDescription] = useState("");
  const [imageUrl, setImageUrl] = useState("");
  const [stoppedConfirm, setStoppedConfirm] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [resultMsg, setResultMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const useBrowserGps = () => {
    setErrorMsg(null);
    if (!navigator.geolocation) {
      setErrorMsg("Browser geolocation is unavailable. Enter coordinates manually or fill Demo Corridor.");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLat(pos.coords.latitude.toFixed(5));
        setLon(pos.coords.longitude.toFixed(5));
      },
      (geoErr) => {
        setErrorMsg(`Location permission unavailable (${geoErr.message}). Enter coordinates manually or use Demo Mode.`);
      }
    );
  };

  const fillDemoCoord = () => {
    setLat("12.99150");
    setLon("80.23370");
    setErrorMsg(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setResultMsg(null);
    if (!user) {
      setErrorMsg("Please sign in first to submit community hazard reports.");
      return;
    }
    const parsedLat = parseFloat(lat);
    const parsedLon = parseFloat(lon);
    if (Number.isNaN(parsedLat) || Number.isNaN(parsedLon)) {
      setErrorMsg("Enter valid numeric coordinates or click Use My Location before submitting.");
      return;
    }
    if (!stoppedConfirm) {
      setErrorMsg("Please confirm you are safely stopped before submitting a report.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await webApi.submitReport({
        category,
        lat: parsedLat,
        lon: parsedLon,
        description: description.trim(),
        image_url: imageUrl.trim() || null,
        reported_while_stopped: true,
        client_report_id: `web-${Date.now()}-${Math.floor(Math.random() * 100000)}`,
      });
      setResultMsg(
        res.is_duplicate
          ? `Matched existing report within 75m — confirmation count is now ${res.report?.confirmations_count}.`
          : "Hazard report submitted as unverified (pending authority review)."
      );
      setDescription("");
    } catch (err: unknown) {
      setErrorMsg(getErrorMessage(err, "Failed to submit report."));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <DesktopShell
      title="Report Road Hazard"
      subtitle="Submit community observations with 75m duplicate detection & authority verification"
    >
      <div className="mx-auto max-w-3xl p-8">
        <div className="mb-6 flex items-center gap-3 rounded-2xl bg-[#D8EFF0] p-4 text-xs font-bold text-[#102F36]">
          <AlertTriangle className="h-5 w-5 shrink-0" />
          <span>
            Safety notice: Submit hazard reports only when safely stopped. Private descriptions and exact coordinates are
            visible only to you and authority reviewers; public feeds display generalized safety markers only.
          </span>
        </div>

        <form onSubmit={handleSubmit} className="space-y-5 rounded-3xl border border-[#235763] bg-[#0B2227] p-7">
          {errorMsg ? (
            <div className="rounded-xl border border-[#DC2626]/40 bg-[#DC2626]/15 p-3 text-xs font-semibold text-[#FCA5A5]">
              {errorMsg}{" "}
              {!user ? (
                <Link href="/login" className="text-[#E6FF58] underline">
                  Sign in here
                </Link>
              ) : null}
            </div>
          ) : null}

          {resultMsg ? (
            <div className="flex items-center gap-2 rounded-xl border border-[#16A34A]/40 bg-[#16A34A]/15 p-3 text-xs font-semibold text-[#86EFAC]">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>{resultMsg}</span>
            </div>
          ) : null}

          <div>
            <label className="mb-2 block text-xs font-bold text-[#D8EFF0] uppercase">Hazard Category</label>
            <div className="flex flex-wrap gap-2">
              {CATEGORIES.map((c) => (
                <button
                  key={c}
                  type="button"
                  onClick={() => setCategory(c)}
                  className={`rounded-full border px-3.5 py-1.5 text-xs font-bold capitalize transition ${
                    category === c
                      ? "border-[#E6FF58] bg-[#E6FF58] text-[#102F36]"
                      : "border-[#235763] bg-[#102F36] text-[#D8EFF0] hover:border-[#9EC0C4]"
                  }`}
                >
                  {c.replace(/_/g, " ")}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-4">
            <div>
              <label className="mb-1 block text-xs font-bold text-[#D8EFF0]">Latitude</label>
              <input
                type="number"
                step="any"
                required
                placeholder="e.g. 12.9915"
                value={lat}
                onChange={(e) => setLat(e.target.value)}
                className="font-mono-tabular w-full rounded-xl border border-[#235763] bg-[#102F36] px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-bold text-[#D8EFF0]">Longitude</label>
              <input
                type="number"
                step="any"
                required
                placeholder="e.g. 80.2337"
                value={lon}
                onChange={(e) => setLon(e.target.value)}
                className="font-mono-tabular w-full rounded-xl border border-[#235763] bg-[#102F36] px-3 py-2 text-sm"
              />
            </div>
            <div className="flex items-end">
              <button
                type="button"
                onClick={useBrowserGps}
                className="flex w-full items-center justify-center gap-1.5 rounded-xl border border-[#235763] bg-[#17424C] py-2 text-xs font-bold text-[#D8EFF0] hover:bg-[#235763]"
              >
                <Crosshair className="h-4 w-4" />
                My Location
              </button>
            </div>
            <div className="flex items-end">
              <button
                type="button"
                onClick={fillDemoCoord}
                className="flex w-full items-center justify-center gap-1.5 rounded-xl border border-[#73784A] bg-[#102F36] py-2 text-xs font-bold text-[#E6FF58] hover:bg-[#17424C]"
              >
                <MapPin className="h-4 w-4" />
                Demo IITM
              </button>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-bold text-[#D8EFF0]">Description</label>
            <textarea
              required
              minLength={4}
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Describe lane position, severity, or visibility hazard..."
              className="w-full rounded-xl border border-[#235763] bg-[#102F36] px-3.5 py-2.5 text-sm"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-bold text-[#D8EFF0]">Optional Image URL (https:// only)</label>
            <input
              type="url"
              value={imageUrl}
              onChange={(e) => setImageUrl(e.target.value)}
              placeholder="https://..."
              className="w-full rounded-xl border border-[#235763] bg-[#102F36] px-3.5 py-2 text-sm"
            />
          </div>

          <label className="flex items-center gap-3 text-sm font-semibold text-[#F4F3E9]">
            <input
              type="checkbox"
              checked={stoppedConfirm}
              onChange={(e) => setStoppedConfirm(e.target.checked)}
              className="h-4 w-4 accent-[#E6FF58]"
            />
            I confirm I am safely stopped off the roadway.
          </label>

          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-2 rounded-xl bg-[#E6FF58] px-6 py-3 text-sm font-extrabold text-[#102F36] hover:bg-[#CBE43B] disabled:opacity-50"
          >
            <Send className="h-4 w-4" />
            {submitting ? "Submitting..." : "Submit Report"}
          </button>
        </form>
      </div>
    </DesktopShell>
  );
}
