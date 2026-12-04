// Small, dependency-free SVG charts following the data-viz spec: 2px lines, ~10% area wash,
// >=8px end dots with a 2px surface ring, hairline solid grid, one y-axis per chart, legend for
// >=2 series, crosshair + tooltip on hover, text in text tokens (never the series colour).
import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { SERIES } from "../lib/format";

// chart chrome follows the theme through CSS variables (see index.css)
const SURFACE = "var(--chart-surface)";
const GRID = "var(--chart-grid)";
const AXIS = "var(--chart-axis)";
const REF = "var(--chart-ref)";

function useWidth() {
  const ref = useRef(null);
  const [w, setW] = useState(600);
  useLayoutEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(200, e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

function niceTicks(min, max, count = 4) {
  if (min === max) { min -= 1; max += 1; }
  const span = max - min;
  const step0 = span / count;
  const mag = Math.pow(10, Math.floor(Math.log10(step0)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= count + 0.5) || mag * 10;
  const lo = Math.floor(min / step) * step;
  const hi = Math.ceil(max / step) * step;
  const out = [];
  for (let v = lo; v <= hi + step / 2; v += step) out.push(+v.toFixed(6));
  return out;
}

const fmtTick = (v) => (Math.abs(v) >= 10000 ? `${Math.round(v / 1000)}K` : v.toLocaleString("en-US", { maximumFractionDigits: 1 }));
const fmtDay = (d) => d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", timeZone: "Asia/Dhaka" });

export function Sparkline({ values, color = SERIES[0], width = 120, height = 34 }) {
  const v = (values || []).filter((x) => x != null);
  if (v.length < 2) return <div style={{ width, height }} />;
  const min = Math.min(...v), max = Math.max(...v);
  const pad = 4;
  const x = (i) => pad + (i / (v.length - 1)) * (width - pad * 2);
  const y = (val) => height - pad - ((val - min) / (max - min || 1)) * (height - pad * 2);
  const d = v.map((val, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(val).toFixed(1)}`).join("");
  const last = v[v.length - 1];
  return (
    <svg width={width} height={height} aria-hidden="true">
      <path d={`${d}L${x(v.length - 1)},${height}L${x(0)},${height}Z`} fill={color} opacity="0.1" />
      <path d={d} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
      <circle cx={x(v.length - 1)} cy={y(last)} r="4" fill={color} style={{ stroke: SURFACE }} strokeWidth="2" />
    </svg>
  );
}

/**
 * series: [{ key, label, color, points: [{ x: Date, y: number }] }]
 * refLine: { y, label }            hairline reference (e.g. 28-day baseline)
 * shadeUntil: Date                 shades the modelled-history region before this date
 */
export function LineChart({ series, refLine, shadeUntil, unit = "", height = 220, fillFirst = true }) {
  const [ref, width] = useWidth();
  const [hover, setHover] = useState(null);
  const m = { l: 44, r: 16, t: 14, b: 26 };
  const all = series.flatMap((s) => s.points);
  const xs = all.map((p) => +p.x);
  const ysAll = all.map((p) => p.y).concat(refLine ? [refLine.y] : []);
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  const ticks = useMemo(() => niceTicks(Math.min(...ysAll) * 0.96, Math.max(...ysAll) * 1.02), [ysAll.join(",")]);
  const y0 = ticks[0], y1 = ticks[ticks.length - 1];
  const W = width, H = height;
  const sx = (v) => m.l + ((v - x0) / (x1 - x0 || 1)) * (W - m.l - m.r);
  const sy = (v) => H - m.b - ((v - y0) / (y1 - y0 || 1)) * (H - m.t - m.b);
  const xTicks = useMemo(() => {
    const n = Math.max(2, Math.floor((W - m.l - m.r) / 110));
    return Array.from({ length: n + 1 }, (_, i) => new Date(x0 + ((x1 - x0) * i) / n));
  }, [W, x0, x1]);

  const onMove = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = e.clientX - r.left;
    const t = x0 + ((px - m.l) / (W - m.l - m.r)) * (x1 - x0);
    const base = series[0].points;
    let best = base[0];
    for (const p of base) if (Math.abs(+p.x - t) < Math.abs(+best.x - t)) best = p;
    setHover({ x: best.x, px: sx(+best.x) });
  };

  if (!all.length) return null;
  return (
    <div ref={ref} className="relative w-full select-none">
      {series.length > 1 && (
        <div className="mb-2 flex flex-wrap gap-4 text-xs text-fg-2">
          {series.map((s) => (
            <span key={s.key} className="flex items-center gap-1.5">
              <span className="inline-block h-[3px] w-4 rounded-full" style={{ background: s.color }} />
              {s.label}
            </span>
          ))}
        </div>
      )}
      <svg width={W} height={H} onMouseMove={onMove} onMouseLeave={() => setHover(null)} className="overflow-visible">
        {shadeUntil && +shadeUntil > x0 && (
          <g>
            <rect x={m.l} y={m.t} width={Math.max(0, sx(+shadeUntil) - m.l)} height={H - m.t - m.b} style={{ fill: "var(--chart-shade)" }} />
            <text x={m.l + 6} y={m.t + 12} style={{ fill: AXIS }} fontSize="10">modelled history</text>
          </g>
        )}
        {ticks.map((t) => (
          <g key={t}>
            <line x1={m.l} x2={W - m.r} y1={sy(t)} y2={sy(t)} style={{ stroke: GRID }} />
            <text x={m.l - 8} y={sy(t) + 3.5} textAnchor="end" style={{ fill: AXIS }} fontSize="10.5" className="num">{fmtTick(t)}</text>
          </g>
        ))}
        {xTicks.map((d, i) => (
          <text key={i} x={sx(+d)} y={H - 6} textAnchor={i === 0 ? "start" : i === xTicks.length - 1 ? "end" : "middle"} style={{ fill: AXIS }} fontSize="10.5">{fmtDay(d)}</text>
        ))}
        {refLine && (
          <g>
            <line x1={m.l} x2={W - m.r} y1={sy(refLine.y)} y2={sy(refLine.y)} style={{ stroke: REF }} strokeOpacity="0.55" />
            <text x={W - m.r} y={sy(refLine.y) - 5} textAnchor="end" style={{ fill: REF }} fontSize="10.5">{refLine.label}</text>
          </g>
        )}
        {series.map((s, si) => {
          const pts = s.points;
          const d = pts.map((p, i) => `${i ? "L" : "M"}${sx(+p.x).toFixed(1)},${sy(p.y).toFixed(1)}`).join("");
          const last = pts[pts.length - 1];
          return (
            <g key={s.key}>
              {fillFirst && si === 0 && (
                <path d={`${d}L${sx(+last.x)},${H - m.b}L${sx(+pts[0].x)},${H - m.b}Z`} fill={s.color} opacity="0.1" />
              )}
              <path d={d} fill="none" stroke={s.color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
              <circle cx={sx(+last.x)} cy={sy(last.y)} r="4.5" fill={s.color} style={{ stroke: SURFACE }} strokeWidth="2" />
            </g>
          );
        })}
        {hover && (
          <g pointerEvents="none">
            <line x1={hover.px} x2={hover.px} y1={m.t} y2={H - m.b} style={{ stroke: REF }} strokeOpacity="0.5" />
            {series.map((s) => {
              const p = s.points.find((q) => +q.x === +hover.x);
              return p ? <circle key={s.key} cx={hover.px} cy={sy(p.y)} r="4.5" fill={s.color} style={{ stroke: SURFACE }} strokeWidth="2" /> : null;
            })}
          </g>
        )}
      </svg>
      {hover && (
        <div
          className="pointer-events-none absolute top-6 z-10 min-w-[150px] rounded-lg border border-white/10 bg-ink-800/95 px-3 py-2 text-xs shadow-xl"
          style={{ left: Math.min(Math.max(hover.px + 12, 0), W - 170) }}
        >
          <div className="mb-1 font-semibold text-fg">{fmtDay(hover.x)}</div>
          {series.map((s) => {
            const p = s.points.find((q) => +q.x === +hover.x);
            return p ? (
              <div key={s.key} className="flex items-center justify-between gap-4 text-fg-2">
                <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: s.color }} />{s.label}</span>
                <span className="num font-semibold text-fg">{p.y.toLocaleString("en-US", { maximumFractionDigits: 1 })} {unit}</span>
              </div>
            ) : null;
          })}
        </div>
      )}
    </div>
  );
}

/** Horizontal bars, labelled directly (identity never by colour alone). rows: [{key,label,value,color,sub}] */
export function BarList({ rows, max = 1, format = (v) => `${Math.round(v * 100)}%`, thickness = 10 }) {
  const [hover, setHover] = useState(null);
  return (
    <div className="space-y-3">
      {rows.map((r) => (
        <div key={r.key} onMouseEnter={() => setHover(r.key)} onMouseLeave={() => setHover(null)} className="group">
          <div className="mb-1.5 flex items-baseline justify-between gap-3 text-[0.82rem]">
            <span className={`flex items-center gap-2 ${hover === r.key ? "text-fg" : "text-fg-2"}`}>
              <span className="h-2.5 w-2.5 rounded-[3px]" style={{ background: r.color }} />
              {r.label}
            </span>
            <span className="num font-semibold text-fg">{format(r.value)}</span>
          </div>
          <div className="w-full rounded-r-[4px] bg-white/[0.05]" style={{ height: thickness }}>
            <div
              className="h-full rounded-r-[4px]"
              style={{ width: `${Math.max(1.5, (r.value / max) * 100)}%`, background: r.color, opacity: hover && hover !== r.key ? 0.55 : 1, transition: "width .8s cubic-bezier(.2,.7,.2,1), opacity .15s" }}
            />
          </div>
          {r.sub && hover === r.key && <div className="mt-1.5 text-xs text-fg-3">{r.sub}</div>}
        </div>
      ))}
    </div>
  );
}
