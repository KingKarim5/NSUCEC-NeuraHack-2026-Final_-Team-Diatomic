"""Script-agnostic views of a citizen report (Bangla / English / Banglish).

Citizens write the same complaint in three scripts and many spellings:
    ধানমন্ডি ২৭-এ পানি নেই  |  dhanmondi 27 e pani nei  |  Danmondi 27 no water
A character TF-IDF on the raw text sees almost nothing in common (cosine ~0.07), so a
transliterated repost looks like an independent witness and a misspelt landmark is lost.

This module gives every report two extra, language-independent views:

  skeleton  phonetic consonant key shared by all three scripts. Bangla is romanised letter by
            letter, Latin digraphs are folded (dh->d, sh/ch/chh->s, ph->f, ...), vowels are dropped
            except a word-initial one, and doubled consonants collapse:
                ধানমন্ডি / Dhanmondi / Danmondi -> 'dnmnd'   পানি / pani / paani -> 'pn'
                বেড়িবাঁধ / beribadh / beribad   -> 'brbd'    লিক / leak -> 'lk'
  concepts  tokens mapped to concept ids (WATER, PRESSURE, LOW, LEAK, ...) with negation bound
            to the concept it negates, in both word orders:
                'পানি নেই', 'pani nai', 'no water'  -> WATER__NEG
                'লিক নেই', 'no leak'                -> LEAK__NEG
            Bangla/Banglish negators follow the word they negate (SOV); English ones precede it.

Everything is a pure function with no model state: cheap, deterministic, testable.
"""
import re
import unicodedata

from ..util import ASCII_DIGITS

# ---------------------------------------------------------------- Bangla -> Latin (letter level)
_BN_CONS = {
    "ক": "k", "খ": "kh", "গ": "g", "ঘ": "gh", "ঙ": "ng", "চ": "ch", "ছ": "chh", "জ": "j", "ঝ": "jh",
    "ঞ": "n", "ট": "t", "ঠ": "th", "ড": "d", "ঢ": "dh", "ণ": "n", "ত": "t", "থ": "th", "দ": "d",
    "ধ": "dh", "ন": "n", "প": "p", "ফ": "ph", "ব": "b", "ভ": "bh", "ম": "m", "য": "j", "র": "r",
    "ল": "l", "শ": "sh", "ষ": "sh", "স": "s", "হ": "h", "ড়": "r", "ঢ়": "rh", "য়": "y", "ৎ": "t",
    "ং": "ng", "ঃ": "h",
}
_BN_VOWEL = {
    "অ": "o", "আ": "a", "ই": "i", "ঈ": "i", "উ": "u", "ঊ": "u", "ঋ": "ri", "এ": "e", "ঐ": "oi",
    "ও": "o", "ঔ": "ou", "া": "a", "ি": "i", "ী": "i", "ু": "u", "ূ": "u", "ৃ": "ri", "ে": "e",
    "ৈ": "oi", "ো": "o", "ৌ": "ou",
}
_BN_SILENT = {"্", "ঁ", "়", "‌", "‍"}   # hasanta, chandrabindu, nukta, ZWNJ, ZWJ
_BN_RANGE = re.compile(r"[ঀ-৿]")
_NUKTA_PAIRS = [("ড়", "r"), ("ঢ়", "rh"), ("য়", "y"),
                ("ড়", "r"), ("ঢ়", "rh"), ("য়", "y"),
                ("্য", "y")]          # ya-phala (শ্যামলী = shyamoli) is a glide, not 'j'

# Latin folding: Banglish has no standard spelling, so the key keeps only what writers agree on.
_FOLDS = [("chh", "s"), ("ch", "s"), ("sh", "s"), ("kh", "k"), ("gh", "g"), ("jh", "j"), ("th", "t"),
          ("dh", "d"), ("ph", "f"), ("bh", "b"), ("rh", "r"), ("ng", "n"), ("ck", "k"), ("z", "j"),
          ("v", "b"), ("q", "k"), ("x", "ks"), ("c", "s")]
_VOWELS = set("aeiouy")


def romanise(word):
    """Letter-level Bangla -> Latin (no inherent vowel; the skeleton ignores vowels anyway)."""
    if not _BN_RANGE.search(word):
        return word
    # NFC keeps ড় / ঢ় / য় decomposed (letter + nukta): map the pairs before the letter loop
    for pair, lat in _NUKTA_PAIRS:
        word = word.replace(pair, lat)
    out = []
    for ch in word:
        if ch in _BN_CONS:
            out.append(_BN_CONS[ch])
        elif ch in _BN_VOWEL:
            out.append(_BN_VOWEL[ch])
        elif ch in _BN_SILENT:
            continue
        else:
            out.append(ch)
    return "".join(out)


def word_key(word):
    """Phonetic consonant key of one token ('' for punctuation)."""
    w = romanise(unicodedata.normalize("NFC", word)).lower().translate(ASCII_DIGITS)
    w = re.sub(r"[^a-z0-9]", "", w)
    if not w:
        return ""
    if w.isdigit():
        return w
    for a, b in _FOLDS:
        w = w.replace(a, b)
    head = ""
    if w[0] in _VOWELS and w[0] != "y":
        head = "a" if w[0] in "ao" else "i" if w[0] in "ei" else "u"
    body = []
    for ch in w:
        if ch in _VOWELS:
            continue
        if not body or body[-1] != ch:
            body.append(ch)
    return head + "".join(body)


_SPLIT_DIGITS = re.compile(r"(?<=[a-zঀ-৯])(?=\d)|(?<=\d)(?=[a-zঀ-৯])")


def tokens(norm):
    """Tokens of already-normalised text, with letter/digit runs split ('mirpur10' -> mirpur 10)."""
    return _SPLIT_DIGITS.sub(" ", norm).split()


def skeleton(norm):
    return " ".join(k for k in (word_key(t) for t in tokens(norm)) if k)


# ---------------------------------------------------------------- concept lexicon
# Seed words in any script; each is indexed by its skeleton, so unseen spellings of the same
# word ('paani', 'panii', 'পানি') land on the same concept automatically.
CONCEPT_SEEDS = {
    "WATER": ["pani", "paani", "panir", "panite", "পানি", "পানির", "পানিতে", "water", "jol", "জল"],
    "SUPPLY": ["supply", "সাপ্লাই", "sorboraho", "সরবরাহ", "wasa"],
    "COME": ["ashe", "ase", "asche", "ashche", "aschena", "asena", "আসে", "আসছে", "আসেনা", "come",
             "coming", "arrive", "getting"],
    "DRIP": ["porche", "pore", "পড়ছে", "পড়ে", "falling", "dripping"],
    "PRESSURE": ["chap", "চাপ", "pressure", "প্রেসার", "force", "flow"],
    "LOW": ["kom", "কম", "low", "weak", "trickle", "alpo", "অল্প", "slow", "slowly", "aste", "আস্তে", "thin"],
    "LEAK": ["leak", "leaking", "leakage", "লিক", "burst", "fete", "ফেটে", "fatse", "ফাটছে", "fata", "ফাটা",
             "broken", "bhanga", "ভাঙা", "overflow", "gushing", "spraying", "beriye", "বেরিয়ে"],
    "WASTE": ["nosto", "নষ্ট", "waste", "wasting", "wasted"],
    "PIPE": ["pipe", "পাইপ", "line", "লাইন", "main", "mains", "joint"],
    "TAP": ["kol", "kole", "কল", "কলে", "tap", "taps", "faucet", "shower"],
    "FLOOD": ["jolabaddho", "jolabaddhota", "জলাবদ্ধ", "জলাবদ্ধতা", "waterlogging", "waterlogged", "flood",
              "flooded", "flooding", "joma", "jome", "জমা", "জমে", "drain", "ড্রেন"],
    "DIRTY": ["moyla", "ময়লা", "dirty", "smell", "smells", "গন্ধ", "gondho", "durgondho", "দুর্গন্ধ", "ghola",
              "ঘোলা", "muddy", "brown", "contaminated", "polluted"],
    "DRY": ["dry", "shukna", "শুকনা", "empty"],
    "STOP": ["bondho", "বন্ধ", "stopped", "stop", "cut", "off"],
    "BILL": ["bill", "বিল", "billing", "charge", "meter", "মিটার"],
    "HIGH": ["beshi", "বেশি", "high", "too", "extra"],
    "HELP": ["help", "সাহায্য", "please", "plz", "pls", "urgent", "problem", "somossa", "সমস্যা"],
    "ROAD": ["road", "rasta", "rastay", "রাস্তা", "রাস্তায়", "street"],
}
# English negators bind to the NEXT concept; Bangla/Banglish ones to the PREVIOUS one.
NEG_RIGHT = {"no", "not", "never", "nothing", "dont", "doesnt", "isnt", "without", "zero", "none"}
NEG_LEFT = {"na", "nai", "nei", "noy", "nay", "nah", "না", "নাই", "নেই", "নয়", "নয়", "নি"}
CLAIM_CONCEPTS = {"WATER", "SUPPLY", "COME", "DRIP", "PRESSURE", "LOW", "LEAK", "WASTE", "PIPE", "TAP", "FLOOD",
                  "DIRTY", "DRY", "STOP", "BILL", "HIGH"}

CONCEPT_BY_KEY = {}
for _c, _words in CONCEPT_SEEDS.items():
    for _w in _words:
        _k = word_key(_w)
        if _k and len(_k) >= 2:
            CONCEPT_BY_KEY.setdefault(_k, _c)
# raw-token lookups for very short words whose skeleton would be too generic
CONCEPT_BY_RAW = {"পাইপ": "PIPE", "pipe": "PIPE", "kol": "TAP", "কল": "TAP"}
# exact seed words always mean their concept; any OTHER word whose skeleton matches a known place
# is a place ('shamoli' is Shyamoli even though its key equals that of 'smell')
for _c, _words in CONCEPT_SEEDS.items():
    for _w in _words:
        CONCEPT_BY_RAW.setdefault(_w, _c)
_NEG_KEYS = {word_key(w) for w in NEG_LEFT}


def _is_neg(raw):
    return raw in NEG_RIGHT or raw in NEG_LEFT


def concept_tokens(norm, loc_keys=frozenset()):
    """Concept-tagged token list used by the intent model.

    Locations become LOC (they say where, not what), numbers NUM, known words their concept id,
    other words 'w_<skeleton>'. A negator is attached to the concept it negates (X__NEG)."""
    toks = tokens(norm)
    tagged = []          # (tag, is_claim_concept)
    for t in toks:
        k = word_key(t)
        if not k:
            continue
        if _is_neg(t):
            tagged.append(("NEG_L" if t in NEG_LEFT else "NEG_R", False))
        elif t.isdigit():
            tagged.append(("NUM", False))
        elif t in CONCEPT_BY_RAW:
            c = CONCEPT_BY_RAW[t]
            tagged.append((c, c in CLAIM_CONCEPTS))
        elif k in loc_keys:
            tagged.append(("LOC", False))
        elif k in CONCEPT_BY_KEY:
            c = CONCEPT_BY_KEY[k]
            tagged.append((c, c in CLAIM_CONCEPTS))
        else:
            tagged.append((f"w_{k}", False))
    out = [t for t, _ in tagged]
    for i, (t, _) in enumerate(tagged):
        if t == "NEG_L":
            j = next((j for j in range(i - 1, max(-1, i - 4), -1) if tagged[j][1]), None)
        elif t == "NEG_R":
            j = next((j for j in range(i + 1, min(len(tagged), i + 4)) if tagged[j][1]), None)
        else:
            continue
        if j is None:
            out[i] = "NEG"
        else:
            out[j] = f"{tagged[j][0]}__NEG"
            out[i] = None
    return [t for t in out if t]


def claim_set(concepts):
    """Claim-bearing concepts of a report (used for cross-language duplicate checks)."""
    return {c for c in concepts if c.split("__")[0] in CLAIM_CONCEPTS}
