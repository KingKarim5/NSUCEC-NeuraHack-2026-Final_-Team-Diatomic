"""Role 3 - Citizen reports (Bangla / English / Banglish NLP).

Pipeline per report:
  1. normalise (Unicode NFC, Bangla digits -> ASCII, chandrabindu stripped, punctuation)
  2. detect script / Banglish and correct the language label when it is wrong
  3. intent via BN/EN/Banglish lexicon (no_water, low_pressure, leak, waterlogging, quality, vague)
  4. locate: dma_id_hint -> gazetteer alias match on landmark+text -> lat/lon (polygon / nearest
     centroid <= 1 km). Ambiguous area words (e.g. "Mirpur" spans 2 DMAs) are flagged, never guessed.
  5. dedup into clusters: explicit duplicate_of, char-n-gram TF-IDF cosine (script-agnostic),
     and social-repost collapse (same DMA + intent within 45 min on social channels)
Per DMA the role scores *independent corroboration* (distinct clusters weighted by channel
credibility, intent and recency), so a viral post repeated 8 times counts once.
"""
import math
import re
import unicodedata
from collections import defaultdict

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from ..util import ASCII_DIGITS, clip, haversine_m, hours_between, parse_ts, point_in_polygon

WINDOW_H = 48
RECENCY_TAU_H = 12
CRED = {"app": 1.0, "call_center": 1.0, "ward_booth": 1.0, "social": 0.5}
INTENT_W = {"leak": 1.0, "no_water": 0.9, "low_pressure": 0.8, "waterlogging": 0.4, "quality": 0.3,
            "vague": 0.4, "unknown": 0.3}
INTENTS = {
    "leak": [r"লিক", r"ফেটে", r"ফাটা", r"পানি পড়ছে", r"\bleak", r"\bburst", r"\bfete\b", r"\bfatse\b", r"overflow"],
    "no_water": [r"পানি নেই", r"পানি নাই", r"পানি আসে ?না", r"\bno water\b", r"\bdry\b", r"\bpani (nai|nei)\b",
                 r"\bpani a(s|sh)e ?na\b", r"\bwater nai\b"],
    "low_pressure": [r"চাপ.{0,8}কম", r"কম চাপ", r"\blow pressure\b", r"\bpressure (low|kom)\b", r"\bpani kom\b",
                     r"\btrickle\b", r"\bweak\b"],
    "waterlogging": [r"জলাবদ্ধ", r"\bwaterlog", r"\bflood", r"\bjolabaddh"],
    "quality": [r"ময়লা", r"গন্ধ", r"\bdirty\b", r"\bsmell", r"\bmoyla\b"],
    "vague": [r"\bhelp\b", r"সাহায্য"],
}
BANGLISH = {"pani", "panir", "nai", "nei", "kom", "ase", "ashe", "asena", "matro", "khub", "ekdom", "chap",
            "theke", "raat", "rat", "bondho", "fatse", "fete", "moyla", "kono", "shudhu", "dhore"}


def normalise(text):
    t = unicodedata.normalize("NFC", text or "").lower().translate(ASCII_DIGITS)
    t = t.replace("ঁ", "")  # chandrabindu: বেড়িবাঁধ == বেড়িবাধ
    t = re.sub(r"[\-_,.;:!?/\\()\[\]\"'।|]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def detect_language(text):
    bn = len(re.findall(r"[ঀ-৿]", text))
    lat = len(re.findall(r"[A-Za-z]", text))
    if bn and lat:
        return "mixed"
    if bn:
        return "bn"
    toks = re.findall(r"[a-z]+", text.lower())
    strong = sum(1 for t in toks if t in BANGLISH)
    if strong >= 1 or toks.count("e") >= 2:
        return "banglish"
    return "en"


# Intents that a negation word can cancel ("জলাবদ্ধতা না" = "not waterlogging", "no leak").
# Supply intents (no_water / low_pressure) are themselves negative phrases and are never cancelled.
NEGATABLE = {"leak", "waterlogging", "quality"}
_BN_NEG_AFTER = re.compile(r"^[ঀ-৿]*\s+(না|নয়|নয়|নাই)(?![ঀ-৿])")
_EN_NEG_AFTER = re.compile(r"^[a-z]*\s+(na|noy|nai|not)\b")
_EN_NEG_BEFORE = re.compile(r"\b(not|no|isnt|isn t|never)\s+(a\s+|any\s+)?$")


def _negated(norm, m):
    after, before = norm[m.end():], norm[:m.start()]
    return bool(_BN_NEG_AFTER.match(after) or _EN_NEG_AFTER.match(after) or _EN_NEG_BEFORE.search(before))


def detect_intents_detail(norm):
    """Returns (intents, negated_intents)."""
    found, negated = [], []
    for k, pats in INTENTS.items():
        hits = [m for p in pats for m in re.finditer(p, norm)]
        if not hits:
            continue
        if k in NEGATABLE and all(_negated(norm, m) for m in hits):
            negated.append(k)
            continue
        found.append(k)
    return (found or ["unknown"]), negated


def detect_intents(norm):
    return detect_intents_detail(norm)[0]


class Gazetteer:
    """Alias -> DMA lookup.

    Sources, in order of trust: the landmark gazetteer, the DMA names in dma_master (so a new
    data pack with an incomplete gazetteer still resolves "<DMA name>" mentions), and landmarks
    learned from reports that carry a valid dma_id_hint (only when every hinted report with that
    landmark agrees on one DMA). Area words shared by several DMAs are flagged, never guessed.
    """

    def __init__(self, landmarks, dmas, learned=None):
        self.entries = []
        first_word = defaultdict(set)
        seen = set()

        def add(alias, dma, label, count_first_word=True):
            na = normalise(alias)
            if not na or (na, dma) in seen:
                return
            seen.add((na, dma))
            self.entries.append((na, dma, label))
            if count_first_word:
                first_word[na.split(" ")[0]].add(dma)

        for lm in landmarks:
            for a in [lm["landmark"]] + (lm["aliases"] or "").split("|"):
                add(a, lm["dma_id"], lm["landmark"])
        for dma, info in (dmas or {}).items():
            if info.get("name"):
                add(info["name"], dma, f"DMA name '{info['name']}'")
        known = {e[0] for e in self.entries}
        for alias, dma in (learned or {}).items():
            if normalise(alias) not in known:
                add(alias, dma, f"learned from hinted reports ('{alias}')", count_first_word=False)
        # area words that span several DMAs -> must be flagged, not guessed
        self.ambiguous = {w: sorted(d) for w, d in first_word.items() if len(d) > 1 and len(w) >= 4}
        self.entries.sort(key=lambda e: -len(e[0]))
        self.dmas = dmas

    @staticmethod
    def _pattern(alias):
        if re.search(r"[ঀ-৿]", alias):
            return r"(?<![ঀ-৿])" + re.escape(alias)   # Bangla: allow suffixes (বেড়িবাধে)
        return r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])"

    def match(self, norm):
        hits = []
        for alias, dma, lm in self.entries:
            if re.search(self._pattern(alias), norm):
                hits.append((len(alias), dma, lm, alias))
        if not hits:
            amb = [w for w in self.ambiguous if re.search(self._pattern(w), norm)]
            return None, None, ([f"area word '{w}' spans {', '.join(self.ambiguous[w])}" for w in amb] or None)
        hits.sort(key=lambda h: -h[0])
        best = hits[0]
        others = {h[1] for h in hits if h[1] != best[1] and h[0] == best[0]}
        if others:
            return None, None, [f"landmarks point to several DMAs: {best[1]}, {', '.join(sorted(others))}"]
        return best[1], best[2], None


def locate(rep, gaz, ctx):
    """Returns (dma_id or None, method, notes[])."""
    notes = []
    norm = normalise(f"{rep.get('landmark') or ''} {rep['text']}")
    g_dma, g_lm, g_amb = gaz.match(norm)
    hint = rep.get("dma_id_hint")
    if hint and hint in ctx.dma_info:
        if g_dma and g_dma != hint:
            notes.append(f"hint {hint} disagrees with landmark match {g_dma} - needs review")
        return hint, "dma_id_hint", notes
    if g_dma:
        return g_dma, f"gazetteer ({g_lm})", notes
    if rep.get("lat") is not None and rep.get("lon") is not None:
        for dma, ring in ctx.polygons.items():
            if point_in_polygon(rep["lat"], rep["lon"], ring):
                return dma, "lat/lon in DMA polygon", notes
        best = min(ctx.dma_info.values(), key=lambda d: haversine_m(rep["lat"], rep["lon"], d["centroid_lat"],
                                                                    d["centroid_lon"]))
        dist = haversine_m(rep["lat"], rep["lon"], best["centroid_lat"], best["centroid_lon"])
        if dist <= 1000:
            return best["dma_id"], f"nearest DMA centroid ({dist:.0f} m)", notes
    notes += g_amb or ["no landmark / alias / coordinates resolved"]
    return None, "unresolved", notes


class _UF:
    def __init__(self, items):
        self.p = {i: i for i in items}

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


def learn_landmarks(reports, dma_info):
    """landmark text -> DMA, learned from reports whose dma_id_hint is a known DMA.

    Kept only when all hinted reports naming that landmark agree on a single DMA."""
    votes = defaultdict(set)
    for r in reports:
        lm, hint = (r.get("landmark") or "").strip(), r.get("dma_id_hint")
        if lm and hint in dma_info:
            votes[lm].add(hint)
    return {lm: next(iter(d)) for lm, d in votes.items() if len(d) == 1}


def run(ctx):
    gaz = Gazetteer(ctx.landmarks, ctx.dma_info, learn_landmarks(ctx.reports, ctx.dma_info))
    reps = []
    for r in ctx.reports:
        t = parse_ts(r["ts"])
        age = hours_between(t, ctx.as_of)
        if age < -0.01 or age > WINDOW_H:
            continue
        norm = normalise(r["text"])
        lang = detect_language(r["text"])
        intents, negated = detect_intents_detail(norm)
        supply = [i for i in intents if i in ("leak", "no_water", "low_pressure")]
        primary = max(intents, key=lambda i: INTENT_W[i])
        ambiguous_intent = "waterlogging" in intents and bool(supply)
        dma, method, notes = locate(r, gaz, ctx)
        label_note = None
        if (r["language"] == "en" and lang == "banglish") or (r["language"] == "mixed" and lang == "bn") or \
                (r["language"] == "bn" and lang in ("en", "banglish")):
            label_note = f"language label '{r['language']}' corrected to '{lang}'"
        reps.append(dict(r, _t=t, _age=age, _norm=norm, detected_language=lang, intents=intents,
                         negated_intents=negated, intent=primary, ambiguous_intent=ambiguous_intent, dma=dma,
                         loc_method=method, loc_notes=notes, label_note=label_note))

    # ---- dedup clustering
    ids = [r["report_id"] for r in reps]
    uf = _UF(ids)
    by_id = {r["report_id"]: r for r in reps}
    links = defaultdict(set)
    for r in reps:
        if r.get("duplicate_of") and r["duplicate_of"] in by_id:
            uf.union(r["report_id"], r["duplicate_of"])
            links[r["report_id"]].add("explicit duplicate_of")
    if len(reps) >= 2:
        vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=1)
        X = vec.fit_transform([r["_norm"] for r in reps])
        S = cosine_similarity(X)
        for i in range(len(reps)):
            for j in range(i + 1, len(reps)):
                a, b = reps[i], reps[j]
                same_place = a["dma"] == b["dma"] or a["dma"] is None or b["dma"] is None
                dt = abs(hours_between(a["_t"], b["_t"]))
                if same_place and dt <= 2 and S[i, j] >= 0.6:
                    uf.union(a["report_id"], b["report_id"])
                    links[b["report_id"]].add(f"text similarity {S[i, j]:.2f} with {a['report_id']}")
                elif (a["channel"] == b["channel"] == "social" and a["dma"] and a["dma"] == b["dma"]
                      and dt <= 0.75 and (a["intent"] == b["intent"] or "vague" in (a["intent"], b["intent"]))):
                    uf.union(a["report_id"], b["report_id"])
                    links[b["report_id"]].add(f"social repost of same claim as {a['report_id']}")
    clusters = defaultdict(list)
    for r in reps:
        clusters[uf.find(r["report_id"])].append(r)

    per_dma = defaultdict(list)
    unresolved = []
    for cid, members in clusters.items():
        members.sort(key=lambda m: m["_t"])
        dmas = {m["dma"] for m in members if m["dma"]}
        dma = sorted(dmas)[0] if len(dmas) == 1 else None
        rep0 = members[0]
        cred = max(CRED.get(m["channel"], 0.5) for m in members)
        intent = max((m["intent"] for m in members), key=lambda i: INTENT_W[i])
        iw = INTENT_W[intent] * (0.7 if any(m["ambiguous_intent"] for m in members) else 1.0)
        recency = math.exp(-min(m["_age"] for m in members) / RECENCY_TAU_H)
        c = {"cluster_id": cid, "size": len(members), "channels": sorted({m["channel"] for m in members}),
             "intent": intent, "weight": round(cred * iw * recency, 3), "first_ts": rep0["ts"],
             "last_ts": members[-1]["ts"], "representative": rep0["text"],
             "members": [{"report_id": m["report_id"], "ts": m["ts"], "channel": m["channel"], "text": m["text"],
                          "language": m["language"], "detected_language": m["detected_language"],
                          "intents": m["intents"], "negated_intents": m["negated_intents"],
                          "loc_method": m["loc_method"], "loc_notes": m["loc_notes"],
                          "label_note": m["label_note"], "dedup_reason": sorted(links.get(m["report_id"], [])),
                          "lat": m.get("lat"), "lon": m.get("lon")} for m in members]}
        if dma:
            per_dma[dma].append(c)
        else:
            unresolved.append(c)
    ctx.unresolved_reports = unresolved

    out = {}
    for dma in ctx.dmas:
        cl = per_dma.get(dma, [])
        raw = sum(c["size"] for c in cl)
        if not cl:
            out[dma] = {"role": "reports", "score": 0.0, "confidence": 0.6, "patterns": [],
                        "evidence": [f"No citizen reports in the last {WINDOW_H}h"], "caveats": [],
                        "features": {"raw_count": 0, "unique_clusters": 0, "clusters": []}}
            continue
        eff = sum(c["weight"] for c in cl)
        score = clip(1 - math.exp(-eff / 2.5))
        raw6 = sum(1 for c in cl for m in c["members"] if hours_between(parse_ts(m["ts"]), ctx.as_of) <= 6)
        chans = sorted({ch for c in cl for ch in c["channels"]})
        non_social = [ch for ch in chans if ch != "social"]
        social_w = sum(c["weight"] for c in cl if c["channels"] == ["social"])
        social_share = social_w / eff if eff else 0
        conf = min(0.8, 0.35 + 0.15 * len(non_social) + (0.1 if any(m["lat"] for c in cl for m in c["members"]) else 0))
        caveats = []
        if social_share > 0.6:
            conf = min(conf, 0.5)
            caveats.append(f"{social_share:.0%} of report weight is social media only - unverified")
        viral = raw / len(cl)
        if viral >= 2:
            caveats.append(f"{raw} reports collapse to {len(cl)} independent clusters (x{viral:.1f} repetition)")
        corrections = [m["label_note"] for c in cl for m in c["members"] if m["label_note"]]
        amb = [m["report_id"] for c in cl for m in c["members"] if c["intent"] and
               any("waterlogging" in i for i in m["intents"]) and len(m["intents"]) > 1]
        evidence = [f"{raw} reports in {WINDOW_H}h ({raw6} in last 6h) -> {len(cl)} independent clusters after dedup",
                    f"Channels: {', '.join(chans)}; dominant claim: "
                    f"{max(cl, key=lambda c: c['weight'])['intent'].replace('_', ' ')}"]
        if amb:
            evidence.append(f"Ambiguous wording (waterlogging vs no water): {', '.join(amb)}")
        neg = [f"{m['report_id']} (not {'/'.join(m['negated_intents'])})" for c in cl for m in c["members"]
               if m.get("negated_intents")]
        if neg:
            evidence.append(f"Negation handled - claim read as supply problem: {', '.join(neg)}")
        learned = sorted({m["loc_method"] for c in cl for m in c["members"] if "learned" in m["loc_method"]
                          or "DMA name" in m["loc_method"]})
        if learned:
            evidence.append(f"Located without gazetteer alias: {'; '.join(learned)}")
        if corrections:
            evidence.append(f"{len(corrections)} language label(s) corrected by script/Banglish detection")
        patterns = []
        if raw >= 3 or score >= 0.35:
            patterns.append({"type": "report_cluster", "label": "Citizen report cluster",
                             "evidence": evidence[:2]})
        out[dma] = {"role": "reports", "score": round(score, 3), "confidence": round(conf, 3),
                    "patterns": patterns, "evidence": evidence, "caveats": caveats,
                    "features": {"raw_count": raw, "raw_6h": raw6, "unique_clusters": len(cl),
                                 "effective_independent": round(eff, 2), "viral_ratio": round(viral, 2),
                                 "channels": chans, "social_share": round(social_share, 2),
                                 "clusters": sorted(cl, key=lambda c: -c["weight"]),
                                 "label_corrections": corrections}}
    return out
