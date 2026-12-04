"""Fuzzy landmark -> DMA resolution (runs only after the exact gazetteer match failed).

Citizens misspell and transliterate place names: 'Danmondi 27', 'beribad', 'jatrabary',
'Motijhil', 'mirpur10', 'উত্তরা ৭ নম্বর সেক্টর'. Exact alias matching finds none of them.

Method:
  1. every alias (gazetteer + DMA names + learned) is indexed by its phonetic skeleton
     (text.word_key), which is shared by Bangla, English and Banglish spellings;
  2. candidate spans of 1..k tokens from the report are compared with the aliases
       a) exact skeleton match            (Danmondi -> dnmnd == Dhanmondi)
       b) char 2-3-gram TF-IDF cosine      (beribandh / beribad, typos that change a consonant)
  3. a match is accepted only if it is long enough (>= 3 consonants) and beats the best alias of
     ANY OTHER DMA by a margin; otherwise it is reported as ambiguous, never guessed.
Area words that span several DMAs (e.g. 'Mirpur') stay ambiguous, as in the exact matcher.
"""
from collections import defaultdict

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from .text import CONCEPT_BY_KEY, tokens, word_key

MIN_KEY_LEN = 3
COS_ACCEPT = 0.78
MARGIN = 0.08


class FuzzyGazetteer:
    def __init__(self, entries, ambiguous_words=None):
        """entries: [(normalised alias, dma_id, label)] as built by roles.reports.Gazetteer."""
        self.aliases = []                       # (skeleton, dma, label, alias)
        seen = set()
        for alias, dma, label in entries:
            sk = " ".join(k for k in (word_key(t) for t in tokens(alias)) if k)
            if len(sk.replace(" ", "")) < MIN_KEY_LEN or (sk, dma) in seen:
                continue
            seen.add((sk, dma))
            self.aliases.append((sk, dma, label, alias))
        self.max_len = max((len(a[0].split()) for a in self.aliases), default=1)
        self.ambiguous = {}
        for w, dmas in (ambiguous_words or {}).items():
            k = word_key(w)
            if k:
                self.ambiguous[k] = dmas
        self.vec = None
        if self.aliases:
            self.vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 3)).fit([a[0] for a in self.aliases])
            self.A = self.vec.transform([a[0] for a in self.aliases])

    def _spans(self, norm):
        keys = [k for k in (word_key(t) for t in tokens(norm)) if k]
        spans = set()
        for n in range(1, self.max_len + 1):
            for i in range(len(keys) - n + 1):
                span = keys[i:i + n]
                # a span made only of concept words / numbers is not a place name
                if all(k in CONCEPT_BY_KEY or k.isdigit() for k in span):
                    continue
                s = " ".join(span)
                if len(s.replace(" ", "")) >= MIN_KEY_LEN:
                    spans.add(s)
        return sorted(spans)

    def match(self, norm):
        """Returns (dma, label, score, span, notes) - dma None if nothing confident."""
        if not self.aliases:
            return None, None, 0.0, None, []
        spans = self._spans(norm)
        if not spans:
            return None, None, 0.0, None, []
        best = defaultdict(lambda: (0.0, None, None))          # dma -> (score, label, span)
        span_set = set(spans)
        for sk, dma, label, _ in self.aliases:                  # (a) exact skeleton
            if sk in span_set and len(sk.replace(" ", "")) >= MIN_KEY_LEN:
                # longer aliases are more specific: 'dnmnd 27' beats 'dnmnd'
                score = 1.0 + 0.01 * len(sk)
                if score > best[dma][0]:
                    best[dma] = (score, label, sk)
        if not best:                                            # (b) char n-gram cosine
            S = (self.vec.transform(spans) @ self.A.T).toarray()
            for i, j in zip(*np.nonzero(S >= COS_ACCEPT - MARGIN)):
                sk, dma, label, _ = self.aliases[j]
                # do not let a short span ride on a long alias (or vice versa)
                if abs(len(spans[i]) - len(sk)) > max(3, 0.4 * len(sk)):
                    continue
                if S[i, j] > best[dma][0]:
                    best[dma] = (float(S[i, j]), label, spans[i])
        if not best:
            amb = [k for k in self.ambiguous if k in span_set]
            return None, None, 0.0, None, [f"area word spans {', '.join(self.ambiguous[k])}" for k in amb]
        ranked = sorted(best.items(), key=lambda kv: -kv[1][0])
        (dma, (score, label, span)) = ranked[0]
        runner = ranked[1][1][0] if len(ranked) > 1 else 0.0
        if score < COS_ACCEPT:
            return None, None, score, span, []
        if runner and score - runner < MARGIN:
            others = ", ".join(d for d, _ in ranked[1:] if best[d][0] >= score - MARGIN)
            return None, None, score, span, [f"fuzzy landmark '{span}' fits {dma} and {others} - needs review"]
        if span.split()[0] in self.ambiguous and len(span.split()) == 1:
            return None, None, score, span, [f"area word '{span}' spans {', '.join(self.ambiguous[span])}"]
        return dma, label, round(min(score, 1.0), 2), span, []
