// Plain-language labels and formatting. Everything an operator reads goes through here, so the
// UI never shows internal codes (policy rule ids, model names, raw enums).
import {
  AlertOctagon, AlertTriangle, ArrowUpCircle, CheckCircle2, Info,
} from "lucide-react";

export const SEVERITY = [
  { key: "critical", min: 60, label: "Critical", color: "var(--color-critical)", hex: "#dc3c3d", icon: AlertOctagon },
  { key: "high", min: 40, label: "High", color: "var(--color-serious)", hex: "#f18a59", icon: AlertTriangle },
  { key: "medium", min: 25, label: "Medium", color: "var(--color-warning)", hex: "#fbb315", icon: ArrowUpCircle },
  { key: "low", min: 0, label: "Low", color: "var(--color-good)", hex: "#0aac23", icon: CheckCircle2 },
];
export const severity = (p) => SEVERITY.find((s) => (p ?? 0) >= s.min) || SEVERITY[3];

export const MODE = {
  normal: { label: "Investigate", tone: "aqua", hint: "Signals agree - act on the recommended step." },
  verification_first: { label: "Verify first", tone: "violet", hint: "Reports and meters disagree - confirm before sending a crew." },
  artifact_review: { label: "Data check", tone: "amber", hint: "Looks like a billing or meter-reading artefact, not water loss." },
  degraded: { label: "Sensor data delayed", tone: "rose", hint: "A feed is stale or offline - using last known readings." },
  fallback: { label: "Manual review", tone: "rose", hint: "Automatic ranking is limited right now - review by hand." },
};
export const mode = (m) => MODE[m] || { label: m || "-", tone: "slate", hint: "" };

export const TONE = {
  aqua: "border-cyan-400/30 bg-cyan-400/10 text-cyan-200",
  violet: "border-violet-400/30 bg-violet-400/10 text-violet-200",
  amber: "border-amber-400/30 bg-amber-400/10 text-amber-200",
  rose: "border-rose-400/35 bg-rose-500/10 text-rose-200",
  slate: "border-slate-400/20 bg-slate-400/10 text-slate-300",
  green: "border-emerald-400/30 bg-emerald-400/10 text-emerald-200",
};

// Categorical series palette, one set per theme (each validated against its own surface:
// dark on #0e1526, light on #ffffff - all hard checks pass). Slots keep a FIXED order so a colour
// follows its entity in both themes; applyPalette() swaps the values in place.
const PALETTE = {
  dark: ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef"],
  light: ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2"],
};
export const SERIES = [...PALETTE.dark];

// causes in a FIXED categorical order (colour follows the cause, never its rank)
const CAUSE_SLOT = { leak: 0, demand_surge: 1, supply_interruption: 2, billing_artifact: 3, rumor: 4, sensor_fault: 6 };
export const CAUSES = {
  leak: { label: "Pipe leak / burst", short: "Leak", color: SERIES[0] },
  demand_surge: { label: "Demand surge (heat / usage)", short: "Demand surge", color: SERIES[1] },
  supply_interruption: { label: "Local supply interruption", short: "Supply issue", color: SERIES[2] },
  billing_artifact: { label: "Billing / meter-reading error", short: "Billing error", color: SERIES[3] },
  rumor: { label: "Repeated social posts", short: "Viral posts", color: SERIES[4] },
  sensor_fault: { label: "Sensor / data-feed problem", short: "Sensor issue", color: SERIES[6] },
  normal: { label: "Nothing unusual", short: "Normal", color: "#7b8aa3" },
};
export const cause = (k) => CAUSES[k] || { label: k, short: k, color: "#5b6b85" };

export const ACTIONS = {
  acoustic: "Send acoustic crew to pinpoint the leak",
  degraded_leak: "Check on site - sensor data is delayed",
  verify_reports: "Call back reporters + spot pressure reading",
  artifact_review: "Review billing batch & meter readings",
  sensor_check: "Restore / check the sensor feed",
  monitor: "Keep monitoring",
  monitor_demand: "Keep monitoring the demand rise",
  degraded_hold: "Fix the pressure feed before deciding",
  manual: "Coordinator review",
};

export const ROLE_LABEL = { temporal: "Meter data", hydraulic: "Pressure & field work", reports: "Citizen reports", impact: "Who is affected" };
const ROLE_SLOT = { temporal: 0, hydraulic: 2, reports: 4, impact: 3 };
export const ROLE_COLOR = { temporal: SERIES[0], hydraulic: SERIES[2], reports: SERIES[4], impact: SERIES[3] };

let activePalette = "dark";
export function applyPalette(theme) {
  const key = theme === "light" ? "light" : "dark";
  if (key === activePalette) return;
  activePalette = key;
  PALETTE[key].forEach((c, i) => { SERIES[i] = c; });
  for (const [k, i] of Object.entries(CAUSE_SLOT)) CAUSES[k].color = SERIES[i];
  for (const [k, i] of Object.entries(ROLE_SLOT)) ROLE_COLOR[k] = SERIES[i];
}

export const INTENT = {
  no_water: "No water", low_pressure: "Low pressure", leak: "Leak seen", waterlogging: "Waterlogging",
  quality: "Water quality", billing: "Billing", vague: "General complaint", unknown: "Unclear",
};
export const LANG = { bn: "বাংলা", en: "English", banglish: "Banglish", mixed: "Mixed" };
export const CHANNEL = { social: "Social", app: "App", call_center: "Call centre", ward_booth: "Ward booth", sms: "SMS" };

export const CASE_STATUS = {
  new: { label: "New", tone: "slate" },
  assigned: { label: "Assigned", tone: "aqua" },
  acknowledged: { label: "Acknowledged", tone: "aqua" },
  in_progress: { label: "In progress", tone: "violet" },
  escalated: { label: "Escalated", tone: "rose" },
  resolved: { label: "Resolved", tone: "green" },
  closed: { label: "Closed", tone: "green" },
  false_positive: { label: "False alarm", tone: "slate" },
};

export const CREW_TYPE = {
  acoustic_survey: "Acoustic leak detection", pressure_survey: "Pressure survey", meter_audit: "Meter audit",
  excavation_repair: "Excavation & repair",
};
export const humanize = (s) => (s ? String(s).replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase()) : "");

export const pct = (x, d = 0) => (x == null ? "-" : `${(x * 100).toFixed(d)}%`);
export const signedPct = (x, d = 0) => {
  if (x == null) return "-";
  const v = Number((x * 100).toFixed(d));
  return v === 0 ? `${(0).toFixed(d)}%` : `${v > 0 ? "+" : ""}${v.toFixed(d)}%`;
};
export const num = (x, d = 0) => (x == null ? "-" : Number(x).toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: d }));

const DHAKA = { timeZone: "Asia/Dhaka" };
export const time = (ts) => (ts ? new Date(ts).toLocaleTimeString("en-GB", { ...DHAKA, hour: "2-digit", minute: "2-digit" }) : "-");
export const dateTime = (ts) =>
  ts ? new Date(ts).toLocaleString("en-GB", { ...DHAKA, day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) : "-";
export const day = (ts) => (ts ? new Date(ts).toLocaleDateString("en-GB", { ...DHAKA, day: "2-digit", month: "short" }) : "-");

export function ago(ts, now) {
  if (!ts || !now) return "";
  const m = Math.round((new Date(now) - new Date(ts)) / 60000);
  if (m < 1) return "just now";
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  if (h < 48) return `${h} h ago`;
  return `${Math.round(h / 24)} days ago`;
}

export const confidenceLabel = (c) => (c >= 0.75 ? "High" : c >= 0.5 ? "Medium" : "Low");
export const greeting = (ts) => {
  const h = Number(new Date(ts || Date.now()).toLocaleString("en-GB", { ...DHAKA, hour: "2-digit", hour12: false }));
  return h < 5 ? "Good night" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
};
export const InfoIcon = Info;

// strip statistics jargon (z-scores, CUSUM values) from role evidence lines shown to operators
export const plain = (s) =>
  String(s || "")
    .replace(/\s*\((?:robust )?z=[-\d.]+\)/g, "")
    .replace(/,?\s*(?:robust )?z=[-\d.]+/g, "")
    .replace(/\s*\(S=[^)]*\)/g, "")
    .replace(/\bCUSUM alarm\b/g, "Steady upward drift")
    .replace(/\s{2,}/g, " ")
    .trim();
