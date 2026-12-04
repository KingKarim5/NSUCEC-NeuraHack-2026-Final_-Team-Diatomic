"""Role 1 - Temporal / NRW anomaly.

Per DMA, against its *own* 28-day baseline (window ending 3 days before the latest
observation, so a slow leak onset does not contaminate its own baseline):
  * robust z-scores (median / MAD) of night flow, apparent loss, consumption, inflow
  * one-sided CUSUM on standardised night flow (detects slow drift + onset date)
  * IsolationForest trained on all DMAs' baseline feature vectors -> rarity percentile
  * pattern classifiers: night-flow uplift, apparent-loss widening, billing artifact,
    demand surge (heat), and data-quality flags (stale / estimated)
  * freshness: a DMA whose latest daily reading is more than LATE_HOURS older than the
    platform clock is marked late (confidence lowered, fusion rule P8)
  * inflow_kl is optional in the schema: a DMA without inflow is still analysed on night flow
    and consumption; apparent-loss checks are reported as unavailable, never invented.
  * demand-adjusted night flow (night-flow regression): part of night flow is legitimate night
    use that rises with demand, so a heat wave lifts it without any leak. The expected night flow
    given today's consumption is  nf_b + beta * (cons - cons_b), with beta a Theil-Sen slope fitted
    on the DMA's own baseline, shrunk towards an engineering prior (NIGHT_DEMAND_SHARE of night
    flow scales with demand) in proportion to how much the fit explains (R^2). The residual is
    the night flow demand does NOT explain - the loss signal used by the diagnosis layer.
"""
import math
from datetime import timedelta

import numpy as np
from sklearn.ensemble import IsolationForest

from ..util import clip, fmt_dur, hours_between, parse_ts, sat

BASELINE_DAYS = 28
GUARD_DAYS = 3
LATE_HOURS = 36          # a daily feed that missed its next daily reading
NIGHT_DEMAND_SHARE = 0.35  # assumed share of minimum night flow that is legitimate, demand-driven use
_model_cache = {}
NAN = float("nan")


def _robust(vals):
    v = np.asarray(vals, dtype=float)
    v = v[~np.isnan(v)]
    if v.size == 0:
        return NAN, 1.0
    med = float(np.median(v))
    mad = float(np.median(np.abs(v - med))) * 1.4826
    return med, max(mad, 0.01 * abs(med), 1e-6)


def _feature_rows(rows):
    out = []
    for r in rows:
        inflow = NAN if r["inflow_kl"] is None else r["inflow_kl"]
        out.append((r["night_flow_kl_h"], inflow - r["metered_consumption_kl"], r["metered_consumption_kl"], inflow))
    return out


def _f(x, nd=2):
    """JSON-safe rounded float (NaN -> None)."""
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(x, nd)


def _baseline(rows, latest_ts):
    lo, hi = latest_ts - timedelta(days=BASELINE_DAYS + GUARD_DAYS), latest_ts - timedelta(days=GUARD_DAYS)
    return [r for r in rows if lo <= r["_t"] < hi and r["flags"] == "ok"]


def _stats(base):
    f = np.array(_feature_rows(base), dtype=float)
    return [_robust(f[:, i]) for i in range(4)]


def _z(vec, stats):
    """z-scores; a feature that cannot be computed (no inflow) is 0 = 'no evidence'."""
    out = []
    for i in range(4):
        z = (vec[i] - stats[i][0]) / stats[i][1]
        out.append(0.0 if math.isnan(z) else z)
    return out


def _demand_adjusted_night_flow(base, nf, cons, nf_b, cons_b, nf_scale, billing):
    """Night flow expected from today's demand and the unexplained residual (see module doc)."""
    xs = np.array([r["metered_consumption_kl"] for r in base], dtype=float)
    ys = np.array([r["night_flow_kl_h"] for r in base], dtype=float)
    b_prior = NIGHT_DEMAND_SHARE * nf_b / max(abs(cons_b), 1e-6)
    b_fit, r2 = 0.0, 0.0
    if len(xs) >= 8:
        i, j = np.triu_indices(len(xs), 1)
        dx = xs[j] - xs[i]
        ok = np.abs(dx) > 1e-9
        if ok.sum() >= 5:
            b_fit = float(np.median((ys[j] - ys[i])[ok] / dx[ok]))            # Theil-Sen slope
            res = ys - (np.median(ys - b_fit * xs) + b_fit * xs)
            r2 = clip(1 - float(np.var(res)) / max(float(np.var(ys)), 1e-12))
    beta = r2 * b_fit + (1 - r2) * b_prior
    d_cons = 0.0 if billing else cons - cons_b        # a billing spike is not real demand
    expected = nf_b + beta * d_cons
    resid = nf - expected
    return {"nf_expected": round(expected, 2), "nf_demand_explained_pct": round((expected - nf_b) / max(nf_b, 1e-6), 4),
            "nf_unexplained_pct": round(resid / max(nf_b, 1e-6), 4), "z_night_flow_adj": round(resid / nf_scale, 2),
            "demand_beta": round(beta, 5), "demand_beta_fit_r2": round(r2, 3),
            "demand_beta_source": "fitted on own history" if r2 >= 0.5 else
            ("blend of fit and prior" if r2 > 0.1 else "engineering prior (history does not identify it)")}


def _train_iforest(ctx, per_dma):
    key = ctx.data_version
    if key in _model_cache:
        return _model_cache[key]
    X = []
    for dma, (rows, base, stats) in per_dma.items():
        for r in base:
            X.append(_z(_feature_rows([r])[0], stats))
    if len(X) < 30:
        return None
    X = np.clip(np.array(X), -10, 10)
    model = IsolationForest(n_estimators=150, random_state=7, contamination="auto").fit(X)
    train_scores = model.score_samples(X)
    _model_cache.clear()
    _model_cache[key] = (model, train_scores)
    return _model_cache[key]


def run(ctx):
    per_dma = {}
    for dma in ctx.dmas:
        rows = [dict(r, _t=parse_ts(r["ts"])) for r in ctx.metrics.get(dma, [])
                if r["night_flow_kl_h"] is not None and r["metered_consumption_kl"] is not None]
        rows.sort(key=lambda r: r["_t"])
        if not rows:
            continue
        base = _baseline(rows, rows[-1]["_t"])
        if len(base) < 5:
            continue
        per_dma[dma] = (rows, base, _stats(base))
    model = _train_iforest(ctx, per_dma)
    out = {}
    for dma in ctx.dmas:
        if dma not in per_dma:
            out[dma] = {"role": "temporal", "score": 0.0, "confidence": 0.15, "patterns": [],
                        "evidence": ["Insufficient metric history for a baseline"],
                        "features": {}, "caveats": ["No baseline - temporal signal unavailable"]}
            continue
        out[dma] = _assess(ctx, dma, *per_dma[dma], model)
    return out


def _assess(ctx, dma, rows, base, stats, model):
    latest = rows[-1]
    flags = set(latest["flags"].split("|"))
    vec = _feature_rows([latest])[0]
    z_nf, z_al, z_cons, z_in = _z(vec, stats)
    (nf_b, _), (al_b, _), (cons_b, _), (in_b, _) = stats
    nf, al, cons, inflow = vec
    # apparent loss needs inflow on the latest row AND in the baseline
    has_inflow = not math.isnan(inflow) and not math.isnan(in_b)
    nf_pct = (nf - nf_b) / max(abs(nf_b), 1e-6)
    cons_pct = (cons - cons_b) / max(abs(cons_b), 1e-6)
    if has_inflow:
        in_pct = (inflow - in_b) / max(abs(in_b), 1e-6)
        al_excess = al - al_b
        al_pct = al_excess / max(abs(al_b), 1.0)
    else:
        in_pct, al_excess, al_pct, z_al, z_in = 0.0, 0.0, 0.0, 0.0, 0.0

    # CUSUM on standardised night flow over the last 14 observations
    recent = [r for r in rows if r["_t"] > latest["_t"] - timedelta(days=14)]
    s, cusum, onset, run_start = 0.0, [], None, None
    for r in recent:
        z = (r["night_flow_kl_h"] - nf_b) / stats[0][1]
        prev = s
        s = max(0.0, s + min(z, 8) - 0.5)
        if s > 0 and prev == 0:
            run_start = r["ts"]
        if s == 0:
            run_start = None
        cusum.append(round(s, 2))
    cusum_alarm = s > 4.0
    onset = run_start if cusum_alarm else None

    # 7-day night-flow slope
    last7 = [r for r in rows if r["_t"] > latest["_t"] - timedelta(days=7)]
    slope = float(np.polyfit(range(len(last7)), [r["night_flow_kl_h"] for r in last7], 1)[0]) if len(last7) >= 3 else 0.0

    iso_pct = None
    if model is not None:
        m, train_scores = model
        sc = m.score_samples(np.clip(np.array([[z_nf, z_al, z_cons, z_in]]), -10, 10))[0]
        iso_pct = float((train_scores > sc).mean())  # share of baseline days less anomalous

    patterns, evidence, caveats = [], [], []
    billing = ("billing_batch" in flags) or (has_inflow and (al < 0 or (cons_pct > 0.15 and abs(in_pct) < 0.03)))
    if billing:
        ev = []
        if "billing_batch" in flags:
            ev.append("data_quality_flags = billing_batch")
        if has_inflow:
            ev.append(f"Metered consumption {cons:.0f} kL ({cons_pct:+.0%} vs baseline) while inflow {inflow:.0f} kL "
                      f"({in_pct:+.1%}) did not move")
            ev.append(f"Apparent loss {al:+.0f} kL/day (baseline {al_b:.0f}) - negative loss is the artifact signature")
        else:
            ev.append(f"Metered consumption {cons:.0f} kL ({cons_pct:+.0%} vs baseline); no inflow reading to "
                      "cross-check")
        patterns.append({"type": "billing_artifact", "label": "Suspected billing / metering artifact", "evidence": ev})

    adj = _demand_adjusted_night_flow(base, nf, cons, nf_b, cons_b, stats[0][1], billing)
    nf_uplift = (nf_pct >= 0.08 and z_nf >= 3) or (cusum_alarm and nf_pct >= 0.05 and z_nf >= 1.5)
    if nf_uplift and not billing:
        ev = [f"Night flow {nf:.1f} kL/h vs 28d baseline {nf_b:.1f} ({nf_pct:+.0%}, robust z={z_nf:.1f})"]
        if cusum_alarm:
            ev.append(f"CUSUM alarm (S={s:.1f} > 4); drift run started {onset[:10] if onset else 'n/a'}")
        if slope > 0.1:
            ev.append(f"Rising {slope:+.2f} kL/h per day over last {len(last7)} days")
        patterns.append({"type": "night_flow_uplift", "label": "Night-flow uplift", "evidence": ev})

    al_widen = al_excess > 0 and z_al >= 3 and al_pct >= 0.25 and not billing
    if al_widen:
        patterns.append({"type": "apparent_loss_widening", "label": "Apparent loss widening", "evidence": [
            f"Apparent loss (inflow - metered) {al:.0f} kL/day vs baseline {al_b:.0f} ({al_pct:+.0%}, z={z_al:.1f})"]})

    demand = cons_pct >= 0.05 and in_pct >= 0.04 and not billing
    if demand:
        patterns.append({"type": "demand_surge", "label": "Demand surge (e.g. heat)", "evidence": [
            f"Metered consumption {cons_pct:+.0%} and inflow {in_pct:+.0%} rose together",
            "Night flow " + ("also rose - demand alone does not explain it" if nf_uplift else
                             "flat - consistent with daytime demand, not loss"),
            f"Night-flow regression: demand explains {adj['nf_demand_explained_pct']:+.1%} of night flow, "
            f"{adj['nf_unexplained_pct']:+.1%} is unexplained (beta from {adj['demand_beta_source']})"]})

    # leak score
    cusum_now = cusum_alarm and z_nf >= 1.5   # drift must still be present on the latest day
    score = (0.35 * sat(max(z_nf, 0) / 5) + 0.30 * sat(max(z_al, 0) / 5) + 0.15 * float(cusum_now)
             + 0.20 * (iso_pct if iso_pct is not None else 0.5 * sat(max(z_nf, 0) / 5)))
    if billing:
        score *= 0.15
    elif demand and not (nf_uplift or al_widen):
        score *= 0.4
    if not (nf_uplift or al_widen) and not billing:
        score = min(score, 0.15)
    score = clip(score)

    # confidence
    n_base = len(base)
    conf = 0.45 + 0.45 * min(n_base / 21, 1.0)
    gen_share = sum(1 for r in base if r["is_generated"]) / n_base
    if gen_share > 0.5:
        caveats.append(f"Baseline is {gen_share:.0%} synthetic history (labelled) - see data note")
        conf *= 0.95
    if "estimated" in flags or "interpolated" in flags:
        conf *= 0.75
        caveats.append(f"Latest reading flagged {'|'.join(sorted(flags))}")
    if billing:
        conf *= 0.8
    if not has_inflow:
        conf *= 0.8
        caveats.append("No inflow reading for this DMA - apparent-loss and billing cross-checks unavailable; "
                       "night flow and consumption only")
    age_h = hours_between(latest["_t"], ctx.as_of)
    stale_info = None
    # newer flag-only overlay (scenario C): readings retained, flags applied
    ovl = ctx.flag_overlays.get(dma)
    if ovl and parse_ts(ovl["ts"]) >= latest["_t"]:
        oflags = set(ovl["flags"].split("|"))
        if oflags & {"stale", "estimated"}:
            conf *= 0.5
            stale_info = {"flags": sorted(oflags), "flag_ts": ovl["ts"], "values_observed_at": latest["ts"]}
            caveats.append(f"Metrics flagged {'|'.join(sorted(oflags))} at {ovl['ts']}; using last known "
                           f"readings observed {latest['ts']} ({fmt_dur(age_h)} old)")
            flags |= oflags
    # the reading itself arrived already flagged stale (CSV flag, not an overlay)
    if stale_info is None and "stale" in flags:
        conf *= 0.5
        stale_info = {"flags": sorted(flags), "flag_ts": latest["ts"], "values_observed_at": latest["ts"]}
        caveats.append(f"Latest reading ({latest['ts']}) arrived flagged {'|'.join(sorted(flags))} - treated as "
                       "stale data")
    # freshness: a daily feed that missed its next reading
    late_h = None
    if age_h > LATE_HOURS:
        late_h = round(age_h, 1)
        conf *= 0.8
        caveats.append(f"Latest metrics are {fmt_dur(age_h)} old (no reading since {latest['ts']}) - late data")

    if not patterns:
        loss_txt = (f"apparent loss {al:.0f} kL/day (baseline {al_b:.0f})" if has_inflow
                    else "apparent loss unavailable (no inflow)")
        evidence.append(f"Night flow {nf:.1f} kL/h ({nf_pct:+.1%} vs 28d baseline {nf_b:.1f}); "
                        f"{loss_txt} - within normal range")
    for p in patterns:
        evidence += p["evidence"]
    if iso_pct is not None:
        evidence.append(f"IsolationForest: latest day more unusual than {iso_pct:.0%} of baseline days")

    e1 = max(al_excess, 0.0)
    e2 = max(nf - nf_b, 0.0) * 24
    band = None
    if (nf_uplift or al_widen) and not billing:
        vals = [v for v in (e1, e2) if v > 0]
        band = [round(min(vals) * 0.9), round(max(vals) * 1.1)]

    return {
        "role": "temporal", "score": round(score, 3), "confidence": round(clip(conf), 3),
        "patterns": patterns, "evidence": evidence, "caveats": caveats,
        "features": {
            "latest_ts": latest["ts"], "night_flow": nf, "night_flow_baseline": round(nf_b, 2),
            "night_flow_pct": round(nf_pct, 4), "z_night_flow": round(z_nf, 2),
            "has_inflow": has_inflow, "late_hours": late_h,
            "apparent_loss": _f(al, 1) if has_inflow else None,
            "apparent_loss_baseline": _f(al_b, 1) if has_inflow else None,
            "apparent_loss_excess": round(al_excess, 1), "z_apparent_loss": round(z_al, 2),
            "consumption_pct": round(cons_pct, 4), "inflow_pct": round(in_pct, 4),
            "cusum": round(s, 2), "cusum_alarm": cusum_alarm, "drift_onset": onset,
            "slope_7d": round(slope, 3), "iforest_rarity": None if iso_pct is None else round(iso_pct, 3),
            "baseline_days": n_base, "baseline_generated_share": round(gen_share, 2),
            "flags": sorted(flags), "nrw_band_kl_day": band, "stale": stale_info, **adj,
            "billing_artifact": billing, "demand_surge": demand, "nf_uplift": nf_uplift,
            "al_widening": al_widen,
        },
    }
