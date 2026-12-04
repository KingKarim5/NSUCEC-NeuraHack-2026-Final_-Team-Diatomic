"""Report de-duplication: separate REPOSTS from INDEPENDENT WITNESSES.

The question is not "do these reports say the same thing?" but "is this a second person, or the
same post again?". Ten copies of one viral post are one witness; an app report and a call-centre
call making the same claim are two. Rules, in order (each recorded as the merge reason):

  1. explicit duplicate_of                                    -> same witness
  2. near-verbatim copy, any script: char 2-4-gram TF-IDF cosine on the native text OR on the
     phonetic skeleton (catches 'ধানমন্ডি ২৭-এ পানি নেই' == 'dhanmondi 27 e pani nei');
     the skeleton route also requires a compatible claim     -> same witness
  3. social repost: social channel, same DMA, same claim (or a vague one), within 45 min
                                                              -> same witness
Same claim from a different non-social channel is NOT merged: it is independent corroboration.

All comparisons are restricted to the same place and a 2 h window; reports are sorted by time and
compared inside a sliding window, so the cost is O(n * w) instead of O(n^2).
"""
from collections import defaultdict

from sklearn.feature_extraction.text import TfidfVectorizer

from ..util import hours_between

TEXT_SIM = 0.6
WINDOW_H = 2.0
SOCIAL_REPOST_H = 0.75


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


def _sim_rows(X, i, js):
    return (X[i] @ X[js].T).toarray()[0] if js else []


def cluster(reps):
    """reps: dicts with report_id, _t, _norm, _skel, channel, dma, intent, intents, duplicate_of.

    Returns (clusters {root: [rep]}, links {report_id: set(reasons)})."""
    ids = [r["report_id"] for r in reps]
    uf = _UF(ids)
    by_id = {r["report_id"]: r for r in reps}
    links = defaultdict(set)
    for r in reps:
        if r.get("duplicate_of") and r["duplicate_of"] in by_id:
            uf.union(r["report_id"], r["duplicate_of"])
            links[r["report_id"]].add("explicit duplicate_of")
    if len(reps) >= 2:
        order = sorted(range(len(reps)), key=lambda k: reps[k]["_t"])
        rs = [reps[k] for k in order]
        Xn = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4)).fit_transform([r["_norm"] for r in rs])
        Xs = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4)).fit_transform([r["_skel"] or "_" for r in rs])
        for i, a in enumerate(rs):
            js = []
            for j in range(i + 1, len(rs)):
                if hours_between(a["_t"], rs[j]["_t"]) > WINDOW_H:
                    break
                js.append(j)
            sn, ss = _sim_rows(Xn, i, js), _sim_rows(Xs, i, js)
            for j, s_nat, s_sk in zip(js, sn, ss):
                b = rs[j]
                same_place = a["dma"] == b["dma"] or a["dma"] is None or b["dma"] is None
                if not same_place:
                    continue
                dt = abs(hours_between(a["_t"], b["_t"]))
                same_claim = a["intent"] == b["intent"] or bool(set(a["intents"]) & set(b["intents"]))
                if s_nat >= TEXT_SIM:
                    uf.union(a["report_id"], b["report_id"])
                    links[b["report_id"]].add(f"text similarity {s_nat:.2f} with {a['report_id']}")
                elif s_sk >= TEXT_SIM + 0.1 and same_claim:
                    uf.union(a["report_id"], b["report_id"])
                    links[b["report_id"]].add(f"same text in another script/spelling (phonetic similarity "
                                              f"{s_sk:.2f}) with {a['report_id']}")
                elif (a["channel"] == b["channel"] == "social" and a["dma"] and a["dma"] == b["dma"]
                      and dt <= SOCIAL_REPOST_H and (a["intent"] == b["intent"] or "vague" in (a["intent"], b["intent"]))):
                    uf.union(a["report_id"], b["report_id"])
                    links[b["report_id"]].add(f"social repost of same claim as {a['report_id']}")
    clusters = defaultdict(list)
    for r in reps:
        clusters[uf.find(r["report_id"])].append(r)
    return clusters, links
