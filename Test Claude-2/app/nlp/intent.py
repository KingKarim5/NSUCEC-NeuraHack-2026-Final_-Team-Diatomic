"""Citizen-report intent classifier: TF-IDF + one-vs-rest logistic regression.

Why a model on top of the lexicon: the lexicon (roles/reports.py) is precise but brittle; it
misses unseen phrasing ('tap theke kichu ashe na', 'কল দিয়ে পানি পড়ে না') and spelling variants.
The model generalises because it never sees raw spelling:

  features = word 1-2-gram TF-IDF over CONCEPT tokens  (WATER__NEG, LEAK, LOW PRESSURE ...)
           + char 2-4-gram TF-IDF over the phonetic SKELETON (script- and spelling-invariant)
  model    = one logistic regression per intent (multi-label; 'pipe burst and no water' is both)

Training data (weak supervision, no hand-labelled reports exist): a seeded generator expands
~100 labelled templates in Bangla, English and Banglish with slot fillers taken from THIS data
pack's gazetteer and DMA names, time phrases, fillers, spelling noise and negated distractors
('no leak, just low pressure' is labelled low_pressure only). The model is retrained
automatically when the gazetteer changes, so a new data pack brings its own place names.
ground_truth_tag is never used. Typical training time ~0.5 s on CPU; prediction ~0.2 ms/report.

The final intent of a report is an ensemble (combine()): a lexicon hit is a high-precision
labelling function (noisy-OR with the model), a lexicon negation vetoes the intent, and where
the lexicon is silent the model decides alone.
"""
import random
import threading

import numpy as np
from scipy.sparse import hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from .text import concept_tokens, skeleton, tokens, word_key

LABELS = ("leak", "no_water", "low_pressure", "waterlogging", "quality", "billing", "vague")
THRESHOLD = 0.5
LEXICON_PRECISION = 0.85      # weight of a (non-negated) lexicon hit in the noisy-OR
MODEL_VERSION = "intent-tfidf-lr-1.0"

# ---------------------------------------------------------------- weak-supervision templates
# (template, labels). {L} location, {T} time phrase.
_T = [
    # ---- no_water
    ("{L} no water {T}", "no_water"), ("no water in {L} {T}", "no_water"), ("taps are dry {T}", "no_water"),
    ("water supply stopped {T}", "no_water"), ("not getting any water {T}", "no_water"),
    ("nothing comes from the tap", "no_water"), ("no supply at {L}", "no_water"), ("water not coming {T}", "no_water"),
    ("{L} line dry", "no_water"), ("zero water at home {T}", "no_water"), ("no water since the line was cut", "no_water"),
    ("{L} পানি নেই", "no_water"), ("{L} পানি নাই {T}", "no_water"), ("{T} পানি আসে না", "no_water"),
    ("কলে পানি নেই", "no_water"), ("{T} পানি আসছে না", "no_water"), ("লাইনে পানি নাই", "no_water"),
    ("এক ফোঁটা পানিও নেই", "no_water"), ("পানি সরবরাহ বন্ধ {T}", "no_water"), ("ট্যাপে পানি পড়ছে না {T}", "no_water"),
    ("{L} e pani nai {T}", "no_water"), ("pani ashe na {T}", "no_water"), ("pani nei {L}", "no_water"),
    ("kole pani nai", "no_water"), ("line e pani nai {T}", "no_water"), ("ek fota pani o nai", "no_water"),
    ("pani supply bondho {T}", "no_water"), ("paani aschena {T}", "no_water"), ("kol theke kichu ase na", "no_water"),
    ("{L} te pani ashche na", "no_water"), ("tap e pani pore na {T}", "no_water"),
    # ---- low_pressure
    ("low pressure {L}", "low_pressure"), ("water pressure very low {T}", "low_pressure"),
    ("only a trickle of water {T}", "low_pressure"), ("weak flow in {L}", "low_pressure"),
    ("pressure is too low to reach the roof tank", "low_pressure"), ("water comes very slowly {T}", "low_pressure"),
    ("{L} পানির চাপ খুব কম", "low_pressure"), ("চাপ একদম কম", "low_pressure"), ("পানি খুব আস্তে আসে", "low_pressure"),
    ("অল্প অল্প পানি আসে {T}", "low_pressure"), ("পানির প্রেসার কম {L}", "low_pressure"), ("{T} চাপ কম", "low_pressure"),
    ("{L} e pani kom", "low_pressure"), ("chap ekdom kom", "low_pressure"), ("pressure khub kom {T}", "low_pressure"),
    ("pani khub aste ase", "low_pressure"), ("pressure low {L}", "low_pressure"), ("pani alpo alpo ase {T}", "low_pressure"),
    ("flow ta weak {T}", "low_pressure"), ("{L} shower e pani kom", "low_pressure"), ("matro trickle ase", "low_pressure"),
    # ---- leak
    ("pipe burst near {L}", "leak"), ("water leaking from the main {T}", "leak"), ("leak on the road at {L}", "leak"),
    ("water gushing out of a pipe", "leak"), ("broken pipe wasting water {L}", "leak"), ("pipe leaking {T}", "leak"),
    ("big leak at {L}", "leak"), ("water spraying from the line joint", "leak"),
    ("{L} পাইপ ফেটে পানি পড়ছে", "leak"), ("পাইপ ফেটে পানি নষ্ট হচ্ছে {T}", "leak"), ("লাইনে লিক {L}", "leak"),
    ("পাইপ থেকে পানি বের হচ্ছে", "leak"), ("পাইপ ভাঙা পানি পড়ছে {T}", "leak"), ("{L} মেইন লাইন লিক", "leak"),
    ("{L} pipe fete gese", "leak"), ("pipe fatse pani porche", "leak"), ("line e leak {L}", "leak"),
    ("pipe theke pani beriye ase", "leak"), ("pipe fata pani nosto hocche", "leak"),
    ("pipe bhanga {T}", "leak"), ("main line leak {L}", "leak"),
    # ---- waterlogging
    ("{L} waterlogged after rain", "waterlogging"), ("street flooded {L}", "waterlogging"),
    ("drain overflow and waterlogging", "waterlogging"), ("water standing on the road {T}", "waterlogging"),
    ("{L} জলাবদ্ধতা", "waterlogging"), ("রাস্তায় পানি জমে আছে", "waterlogging"), ("বৃষ্টির পর জলাবদ্ধতা {L}", "waterlogging"),
    ("ড্রেন উপচে পানি জমেছে", "waterlogging"), ("rastay pani joma", "waterlogging"),
    ("goli te pani jome ache {T}", "waterlogging"), ("jolabaddhota {L}", "waterlogging"),
    # ---- quality
    ("dirty water {L}", "quality"), ("water smells bad {T}", "quality"), ("brown muddy water from the tap", "quality"),
    ("contaminated water {L}", "quality"), ("ময়লা পানি আসছে", "quality"), ("পানিতে দুর্গন্ধ {T}", "quality"),
    ("ঘোলা পানি {L}", "quality"), ("পানি থেকে গন্ধ আসে", "quality"), ("pani moyla {L}", "quality"),
    ("panite gondho {T}", "quality"), ("ghola pani ase {T}", "quality"), ("pani te gondho", "quality"),
    # ---- billing (a citizen-side hint of a billing artifact, never a leak)
    ("bill too high this month", "billing"), ("water bill is double {L}", "billing"), ("meter reading wrong", "billing"),
    ("এই মাসে পানির বিল বেশি", "billing"), ("মিটার রিডিং ভুল", "billing"), ("bill onek beshi asche", "billing"),
    ("pani r bill double {L}", "billing"),
    # ---- vague
    ("help {L}", "vague"), ("please help water problem", "vague"), ("সাহায্য দরকার {L}", "vague"),
    ("{L} water problem", "vague"), ("pani niye somossa {L}", "vague"), ("পানির সমস্যা", "vague"),
    ("help water {L}", "vague"), ("urgent plz", "vague"),
    # ---- negated distractors: the negated claim must NOT be learned as that intent
    ("no leak just low pressure", "low_pressure"), ("there is no leak, pressure is low", "low_pressure"),
    ("লিক নেই, চাপ কম", "low_pressure"), ("পাইপে লিক নাই কিন্তু পানির চাপ কম", "low_pressure"),
    ("leak noy, pani kom", "low_pressure"), ("pipe leak nai shudhu chap kom {L}", "low_pressure"),
    ("জলাবদ্ধতা না পানি নেই", "no_water"), ("{L} জলাবদ্ধতা না, পানি নাই", "no_water"),
    ("not flooded, no water at all", "no_water"), ("jolabaddhota na pani nai", "no_water"),
    ("pani moyla na kintu chap kom", "low_pressure"), ("water is not dirty but pressure is low", "low_pressure"),
    ("no waterlogging, the taps are dry", "no_water"), ("লিক নেই, পানি আসে না", "no_water"),
    # ---- combinations
    ("pipe burst and no water {L}", "leak|no_water"), ("পাইপ ফেটে গেছে, পানি নেই", "leak|no_water"),
    ("pipe fete gese pani nai", "leak|no_water"), ("low pressure and dirty water", "low_pressure|quality"),
    ("চাপ কম আর পানি ময়লা", "low_pressure|quality"), ("leak er jonno pressure kom", "leak|low_pressure"),
    # ---- not a water complaint
    ("thank you wasa", ""), ("ধন্যবাদ", ""), ("office kokhon khola", ""), ("what time does the office open", ""),
    ("new connection application", ""), ("নতুন সংযোগের আবেদন", ""),
]
_TIME = ["", "", "since morning", "since last night", "for 2 days", "all day", "সকাল থেকে", "কাল রাত থেকে",
         "২ দিন ধরে", "sokal theke", "kal rat theke", "2 din dhore", "raat theke"]
_GENERIC_LOC = ["", "", "amader elaka", "our area", "আমাদের এলাকায়", "road 5", "block c", "basar samne"]
_SUFFIX = ["", "", " e", "-এ", " te", " area", " এলাকায়"]
_FILLERS = ["", "", "", "bhai", "please", "plz", "WASA", "urgent", "ভাই", "!!!"]


def _noise(word, rng):
    """Banglish spelling noise: the skeleton is mostly invariant to it, the raw text is not."""
    if not word.isascii() or len(word) < 4 or rng.random() > 0.15:
        return word
    i = rng.randrange(1, len(word))
    op = rng.randrange(4)
    if op == 0 and word[i] in "aeiou":
        return word[:i] + word[i + 1:]                              # drop a vowel
    if op == 1 and word[i] not in "aeiou":
        return word[:i] + word[i] + word[i:]                        # double a consonant
    if op == 2:
        return word.replace("a", "o", 1) if "a" in word else word.replace("o", "a", 1)
    return word.replace("i", "ee", 1) if "i" in word else word + "h"


def build_corpus(locations, seed=2026, variants=6):
    rng = random.Random(seed)
    locs = [l for l in locations if l] or ["area"]
    texts, labels = [], []
    for tmpl, lab in _T:
        y = set(filter(None, lab.split("|")))
        for _ in range(variants):
            loc = rng.choice(locs) if rng.random() < 0.7 else rng.choice(_GENERIC_LOC)
            loc = (loc + rng.choice(_SUFFIX)) if loc else ""
            t = tmpl.replace("{L}", loc).replace("{T}", rng.choice(_TIME))
            words = [_noise(w, rng) for w in t.split()]
            if rng.random() < 0.3:
                words = [rng.choice(_FILLERS)] + words if rng.random() < 0.5 else words + [rng.choice(_FILLERS)]
            t = " ".join(w for w in words if w)
            texts.append(t.lower() if rng.random() < 0.5 else t)
            labels.append(y)
    return texts, labels


class IntentModel:
    def __init__(self, locations, normalise):
        self.normalise = normalise
        self.loc_keys = frozenset(k for l in locations for k in (word_key(t) for t in tokens(normalise(l)))
                                  if len(k) >= 3)   # exact concept words still win (text.CONCEPT_BY_RAW)
        texts, labels = build_corpus(locations)
        self.n_train = len(texts)
        self.word_vec = TfidfVectorizer(analyzer=str.split, ngram_range=(1, 1), sublinear_tf=True)
        self.char_vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True, min_df=2)
        X = self._fit_transform(texts)
        Y = np.array([[1 if l in y else 0 for l in LABELS] for y in labels])
        self.models = []
        for j in range(len(LABELS)):
            m = LogisticRegression(C=4.0, class_weight="balanced", max_iter=2000)
            m.fit(X, Y[:, j])
            self.models.append(m)

    def _views(self, texts):
        norms = [self.normalise(t) for t in texts]
        concepts = [concept_tokens(n, self.loc_keys) for n in norms]
        # unigrams + adjacent concept pairs (cheap bigrams over the tagged sequence)
        words = [" ".join(c + [f"{a}+{b}" for a, b in zip(c, c[1:])]) for c in concepts]
        return words, [skeleton(n) for n in norms]

    def _fit_transform(self, texts):
        w, s = self._views(texts)
        return hstack([self.word_vec.fit_transform(w), self.char_vec.fit_transform(s)]).tocsr()

    def predict_proba(self, texts):
        """[{label: p}] for each text."""
        if not texts:
            return []
        w, s = self._views(texts)
        X = hstack([self.word_vec.transform(w), self.char_vec.transform(s)]).tocsr()
        P = np.column_stack([m.predict_proba(X)[:, 1] for m in self.models])
        return [{l: float(P[i, j]) for j, l in enumerate(LABELS)} for i in range(len(texts))]


_cache, _lock = {}, threading.Lock()


def get_model(locations, normalise):
    """Model trained for this gazetteer (cached per process; retrained if the gazetteer changes)."""
    key = tuple(sorted(set(locations)))
    with _lock:
        m = _cache.get(key)
        if m is None:
            m = IntentModel(list(key), normalise)
            _cache.clear()
            _cache[key] = m
        return m


def combine(lex_intents, lex_negated, probs):
    """Ensemble of the lexicon (high-precision labelling function) and the model.

    Returns (intents, probabilities, method)."""
    out = {}
    lex = set(lex_intents) - {"unknown"}
    for l in LABELS:
        pm = probs.get(l, 0.0)
        if l in lex_negated:
            out[l] = min(pm, 0.15)                                   # explicit negation vetoes
        elif l in lex:
            out[l] = 1 - (1 - pm) * (1 - LEXICON_PRECISION)          # noisy-OR
        else:
            out[l] = pm
    intents = [l for l in LABELS if out[l] >= THRESHOLD]
    model_only = [l for l in intents if l not in lex]
    if not intents:
        method = "unknown"
    elif not lex:
        method = "model"
    elif model_only:
        method = "lexicon+model (model added " + ", ".join(model_only) + ")"
    else:
        method = "lexicon+model"
    return (intents or ["unknown"]), {l: round(p, 3) for l, p in out.items()}, method
