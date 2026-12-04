"""Role 3: Citizen Report NLP, Multilingual Gazetteer Mapping, Negation, and Clustering."""

from __future__ import annotations

import difflib
import json
import re
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

# Normalize Bengali digits to ASCII for consistent landmark matching
_BN_DIGIT_MAP = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

NO_WATER_KEYWORDS = (
    "পানি নেই",
    "পানি নাই",
    "পানি আসে না",
    "পানির চাপ",
    "চাপ একদম কম",
    "চাপ কম",
    "low pressure",
    "no water",
    "line dry",
    "pani kom",
    "trickle",
    "water",
)

WATERLOGGING_KEYWORDS = (
    "জলাবদ্ধতা",
    "waterlogging",
    "flooding",
    "stagnant water",
)

NEGATION_TOKENS = ("না", "নয়", "নয়", "not", "no")


def _parse_utc(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)


def _normalize_text(text: str) -> str:
    t = text.translate(_BN_DIGIT_MAP).lower().strip()
    t = re.sub(r"[-–—_/.,!?;:]+", " ", t)
    t = re.sub(r"\s+", " ", t)
    return t


def classify_intent(text: str) -> dict[str, Any]:
    """Classify citizen report intent while respecting Bangla/English negation (e.g. 'জলাবদ্ধতা না পানি নেই')."""
    norm = _normalize_text(text)
    negated_waterlogging = False

    neg_group = "|".join(re.escape(tok) for tok in NEGATION_TOKENS)
    for kw in WATERLOGGING_KEYWORDS:
        if kw in norm:
            # Unicode-safe token boundaries (avoid \b which fails on Bengali combining vowel signs)
            pattern_after = re.compile(rf"(?:^|\s){re.escape(kw)}\s+(?:{neg_group})(?:\s|$)")
            pattern_before = re.compile(rf"(?:^|\s)(?:{neg_group})\s+{re.escape(kw)}(?:\s|$)")
            if pattern_after.search(norm) or pattern_before.search(norm):
                negated_waterlogging = True

    has_no_water = any(kw in norm for kw in NO_WATER_KEYWORDS)
    has_waterlogging = (not negated_waterlogging) and any(kw in norm for kw in WATERLOGGING_KEYWORDS)

    if has_no_water:
        intent = "no_water_low_pressure"
    elif has_waterlogging:
        intent = "waterlogging"
    else:
        intent = "other"

    return {
        "intent": intent,
        "negated_waterlogging": negated_waterlogging,
    }


def resolve_report_dma(
    report: dict[str, Any],
    gazetteer: list[dict[str, Any]],
) -> dict[str, Any]:
    """Map a report to a DMA using dma_id_hint or gazetteer aliases + fuzzy match, flagging ambiguous text."""
    if report.get("dma_id_hint"):
        return {
            "dma_id": report["dma_id_hint"],
            "method": "dma_id_hint",
            "ambiguous": False,
            "needs_review": False,
        }

    search_blob = _normalize_text(f"{report.get('landmark') or ''} {report.get('text') or ''}")

    # Explicit ambiguity guard: bare "mirpur" / "মিরপুর" without sub-sector (10/12/pallabi)
    has_mirpur = ("mirpur" in search_blob) or ("মিরপুর" in search_blob)
    has_mirpur_specifier = any(
        tok in search_blob for tok in ("10", "12", "pallabi", "পল্লবী", "block a")
    )
    if has_mirpur and not has_mirpur_specifier:
        return {
            "dma_id": None,
            "method": "ambiguous_mirpur",
            "ambiguous": True,
            "needs_review": True,
        }

    # Exact substring alias match first (prefer longest alias match)
    exact_matches: dict[str, int] = {}
    for entry in gazetteer:
        candidates = [entry["landmark"]] + entry["aliases"]
        best_len = 0
        for alias in candidates:
            norm_alias = _normalize_text(alias)
            if norm_alias and norm_alias in search_blob:
                best_len = max(best_len, len(norm_alias))
        if best_len > 0:
            prev = exact_matches.get(entry["dma_id"], 0)
            exact_matches[entry["dma_id"]] = max(prev, best_len)

    if len(exact_matches) == 1:
        dma_id = next(iter(exact_matches.keys()))
        return {
            "dma_id": dma_id,
            "method": "gazetteer_exact",
            "ambiguous": False,
            "needs_review": False,
        }
    if len(exact_matches) > 1:
        # Pick uniquely longest match if clearly dominant, else flag ambiguous
        ranked = sorted(exact_matches.items(), key=lambda kv: kv[1], reverse=True)
        if ranked[0][1] > ranked[1][1] + 2:
            return {
                "dma_id": ranked[0][0],
                "method": "gazetteer_exact_longest",
                "ambiguous": False,
                "needs_review": False,
            }
        return {
            "dma_id": None,
            "method": "gazetteer_ambiguous_multi",
            "ambiguous": True,
            "needs_review": True,
        }

    # Fuzzy fallback against landmark field
    landmark_norm = _normalize_text(report.get("landmark") or "")
    best_dma: str | None = None
    best_ratio = 0.0
    second_ratio = 0.0
    if landmark_norm:
        for entry in gazetteer:
            for alias in [entry["landmark"]] + entry["aliases"]:
                ratio = difflib.SequenceMatcher(None, landmark_norm, _normalize_text(alias)).ratio()
                if ratio > best_ratio:
                    if best_dma != entry["dma_id"]:
                        second_ratio = best_ratio
                    best_ratio = ratio
                    best_dma = entry["dma_id"]
                elif entry["dma_id"] != best_dma and ratio > second_ratio:
                    second_ratio = ratio

    if best_dma and best_ratio >= 0.80 and (best_ratio - second_ratio) >= 0.08:
        return {
            "dma_id": best_dma,
            "method": "gazetteer_fuzzy",
            "ambiguous": False,
            "needs_review": False,
        }

    return {
        "dma_id": None,
        "method": "unmapped",
        "ambiguous": True,
        "needs_review": True,
    }


class _UnionFind:
    def __init__(self, items: list[str]) -> None:
        self.parent = {x: x for x in items}

    def find(self, x: str) -> str:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def _cluster_dma_reports(reports: list[dict[str, Any]]) -> dict[str, Any]:
    if not reports:
        return {
            "raw_report_count": 0,
            "deduped_cluster_count": 0,
            "explicit_duplicate_count": 0,
            "duplicate_ratio": 0.0,
            "is_report_flood": False,
            "cluster_classification": "none",
            "channels": [],
            "intents": {},
            "report_score": 0.0,
            "reports": [],
        }

    ids = [r["report_id"] for r in reports]
    id_set = set(ids)
    uf = _UnionFind(ids)

    explicit_dups = 0
    for r in reports:
        dup_of = r.get("duplicate_of")
        if dup_of:
            explicit_dups += 1
            if dup_of in id_set:
                uf.union(r["report_id"], dup_of)

    # Text + time similarity deduplication within a 60-minute window
    parsed_ts = {r["report_id"]: _parse_utc(r["ts"]) for r in reports}
    norm_texts = {r["report_id"]: _normalize_text(r["text"]) for r in reports}

    for i in range(len(reports)):
        for j in range(i + 1, len(reports)):
            ri, rj = reports[i], reports[j]
            dt_min = abs((parsed_ts[ri["report_id"]] - parsed_ts[rj["report_id"]]).total_seconds()) / 60.0
            if dt_min > 60.0:
                continue
            sim = difflib.SequenceMatcher(
                None, norm_texts[ri["report_id"]], norm_texts[rj["report_id"]]
            ).ratio()
            same_landmark_social = (
                ri["channel"] == "social"
                and rj["channel"] == "social"
                and ri.get("landmark")
                and ri.get("landmark") == rj.get("landmark")
                and ri["intent"] == rj["intent"]
                and dt_min <= 20.0
            )
            if sim >= 0.72 or same_landmark_social:
                uf.union(ri["report_id"], rj["report_id"])

    clusters: dict[str, list[str]] = defaultdict(list)
    for r in reports:
        clusters[uf.find(r["report_id"])].append(r["report_id"])

    raw_count = len(reports)
    deduped_count = len(clusters)
    dup_ratio = round((raw_count - deduped_count) / raw_count, 3) if raw_count > 0 else 0.0

    channels = sorted({r["channel"] for r in reports})
    social_count = sum(1 for r in reports if r["channel"] == "social")
    social_share = social_count / raw_count

    intents: dict[str, int] = defaultdict(int)
    for r in reports:
        intents[r["intent"]] += 1

    # Detect social/duplicate burst flood vs genuine multi-source cluster
    is_report_flood = raw_count >= 5 and (dup_ratio >= 0.40 or social_share >= 0.60)
    if is_report_flood:
        cluster_classification = "report_flood"
    elif deduped_count >= 2 and len(channels) >= 2:
        cluster_classification = "multi_source_cluster"
    elif raw_count >= 1:
        cluster_classification = "isolated_reports"
    else:
        cluster_classification = "none"

    # Score based on deduped clusters + channel diversity; dampen burst floods
    base_score = min(1.0, 0.22 * deduped_count + 0.12 * len(channels))
    if is_report_flood:
        base_score = min(base_score, 0.55)

    return {
        "raw_report_count": raw_count,
        "deduped_cluster_count": deduped_count,
        "explicit_duplicate_count": explicit_dups,
        "duplicate_ratio": dup_ratio,
        "is_report_flood": is_report_flood,
        "cluster_classification": cluster_classification,
        "channels": channels,
        "intents": dict(intents),
        "report_score": round(base_score, 4),
        "reports": [
            {
                "report_id": r["report_id"],
                "ts": r["ts"],
                "channel": r["channel"],
                "intent": r["intent"],
                "negated_waterlogging": r["negated_waterlogging"],
                "resolution_method": r["resolution_method"],
                "duplicate_of": r["duplicate_of"],
            }
            for r in reports
        ],
    }


def run_reports_nlp_role(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Map, classify, deduplicate, and cluster citizen reports per DMA."""
    dma_ids = [r["dma_id"] for r in conn.execute("SELECT dma_id FROM dma_master ORDER BY dma_id").fetchall()]

    gazetteer = []
    for row in conn.execute("SELECT * FROM landmark_gazetteer").fetchall():
        entry = dict(row)
        entry["aliases"] = json.loads(entry["aliases"])
        gazetteer.append(entry)

    by_dma: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unmapped_for_review: list[dict[str, Any]] = []

    for row in conn.execute("SELECT * FROM citizen_reports ORDER BY ts ASC").fetchall():
        rep = dict(row)
        intent_info = classify_intent(rep["text"])
        loc_info = resolve_report_dma(rep, gazetteer)
        enriched = {
            **rep,
            "intent": intent_info["intent"],
            "negated_waterlogging": intent_info["negated_waterlogging"],
            "resolved_dma_id": loc_info["dma_id"],
            "resolution_method": loc_info["method"],
            "ambiguous": loc_info["ambiguous"],
        }
        if loc_info["dma_id"] is not None:
            by_dma[loc_info["dma_id"]].append(enriched)
        else:
            unmapped_for_review.append(enriched)

    results: dict[str, dict[str, Any]] = {}
    for dma_id in dma_ids:
        clustered = _cluster_dma_reports(by_dma.get(dma_id, []))
        results[dma_id] = {
            "dma_id": dma_id,
            "role": "reports_nlp",
            **clustered,
            "unmapped_review_count": len(unmapped_for_review),
        }

    return results
