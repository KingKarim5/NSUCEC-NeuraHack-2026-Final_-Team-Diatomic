import { useEffect, useRef, useState } from "react";
import { CASE_STATUS, TONE, mode as modeOf, severity } from "../lib/format";

export function Card({ title, icon: Icon, action, className = "", children, bodyClass = "p-5 pt-4" }) {
  return (
    <section className={`glass ${className}`}>
      {(title || action) && (
        <header className="flex items-center justify-between gap-3 px-5 pt-4">
          <h2 className="card-title">
            {Icon && <Icon size={15} className="text-cyan-300/80" />}
            {title}
          </h2>
          {action}
        </header>
      )}
      <div className={bodyClass}>{children}</div>
    </section>
  );
}

export function SeverityBadge({ priority, size = "sm" }) {
  const s = severity(priority);
  const Icon = s.icon;
  return (
    <span
      className={`chip ${size === "lg" ? "!text-[0.8rem] !px-3 !py-1" : ""}`}
      style={{ color: "var(--color-fg)", borderColor: `${s.hex}66`, background: `${s.hex}22` }}
    >
      <Icon size={size === "lg" ? 14 : 12} style={{ color: s.hex }} />
      {s.label}
    </span>
  );
}

export function ModeBadge({ mode }) {
  const m = modeOf(mode);
  if (mode === "normal") return null;
  return <span className={`chip ${TONE[m.tone]}`} title={m.hint}>{m.label}</span>;
}

export function CaseBadge({ status }) {
  const s = CASE_STATUS[status] || { label: status, tone: "slate" };
  return <span className={`chip ${TONE[s.tone]}`}>{s.label}</span>;
}

export function Chip({ children, tone = "slate", className = "", title }) {
  return <span title={title} className={`chip ${TONE[tone] || ""} ${className}`}>{children}</span>;
}

// smooth count-up for hero numbers
export function CountUp({ value, decimals = 0, duration = 900 }) {
  const [shown, setShown] = useState(value ?? 0);
  const from = useRef(value ?? 0);
  useEffect(() => {
    if (value == null) return;
    const start = performance.now();
    const a = from.current;
    let raf;
    const step = (t) => {
      const k = Math.min(1, (t - start) / duration);
      const e = 1 - Math.pow(1 - k, 3);
      setShown(a + (value - a) * e);
      if (k < 1) raf = requestAnimationFrame(step);
      else from.current = value;
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value, duration]);
  if (value == null) return "-";
  return Number(shown).toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

// priority ring: a single magnitude on a 0-100 scale, coloured by its severity band
export function RingGauge({ value, size = 112, stroke = 9, label = "Priority" }) {
  const s = severity(value);
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const v = Math.max(0, Math.min(100, value || 0));
  return (
    <div className="relative grid place-items-center" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="rgba(148,163,184,0.12)" strokeWidth={stroke} />
        <circle
          cx={size / 2} cy={size / 2} r={r} fill="none" stroke={s.hex} strokeWidth={stroke} strokeLinecap="round"
          strokeDasharray={`${(c * v) / 100} ${c}`} style={{ transition: "stroke-dasharray 0.9s cubic-bezier(.2,.7,.2,1)", filter: `drop-shadow(0 0 8px ${s.hex}88)` }}
        />
      </svg>
      <div className="absolute text-center">
        <div className="text-3xl font-bold num leading-none"><CountUp value={Math.round(v)} /></div>
        <div className="mt-1 text-[0.65rem] uppercase tracking-widest text-fg-3">{label}</div>
      </div>
    </div>
  );
}

// a labelled 0-1 meter (confidence / certainty)
export function Meter({ value, label, hint, color = "#22d3ee" }) {
  const v = Math.max(0, Math.min(1, value || 0));
  return (
    <div title={hint}>
      <div className="mb-1.5 flex items-baseline justify-between text-xs">
        <span className="text-fg-2">{label}</span>
        <span className="num font-semibold text-fg">{Math.round(v * 100)}%</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-white/8">
        <div className="h-full rounded-full" style={{ width: `${v * 100}%`, background: `linear-gradient(90deg, ${color}aa, ${color})`, transition: "width .8s" }} />
      </div>
    </div>
  );
}

export function Skeleton({ className = "" }) {
  return <div className={`skeleton ${className}`} />;
}

export function Empty({ icon: Icon, title, body }) {
  return (
    <div className="grid place-items-center gap-2 py-10 text-center">
      {Icon && <Icon size={28} className="text-fg-3" />}
      <div className="font-semibold text-fg-2">{title}</div>
      {body && <div className="max-w-sm text-sm text-fg-3">{body}</div>}
    </div>
  );
}

export function SectionHeading({ eyebrow, title, children }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4 animate-float-in">
      <div>
        {eyebrow && <div className="mb-1 text-xs font-semibold uppercase tracking-[0.2em] text-cyan-300/80">{eyebrow}</div>}
        <h1 className="text-[1.75rem] font-bold tracking-tight">{title}</h1>
      </div>
      {children}
    </div>
  );
}
