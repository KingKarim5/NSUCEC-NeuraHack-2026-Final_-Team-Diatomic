"""NLP models of the reports role: script-independent views, intent model, fuzzy gazetteer, dedup."""
import csv
from datetime import datetime, timedelta, timezone

import pytest

from app import config
from app.nlp import intent as intent_model
from app.nlp.dedup import cluster
from app.nlp.eval_set import DEDUP_PAIRS, INTENT_CHALLENGE, LANDMARK_CHALLENGE
from app.nlp.geo import FuzzyGazetteer
from app.nlp.text import concept_tokens, skeleton, word_key
from app.roles import reports
from app.roles.reports import Gazetteer, detect_intents_detail, normalise


def _pack(name):
    with open(config.DATA_PACK_DIR / "samples" / name, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def gaz():
    return Gazetteer(_pack("landmark_gazetteer.csv"), {d["dma_id"]: d for d in _pack("dma_master.csv")})


@pytest.fixture(scope="module")
def model(gaz):
    return intent_model.get_model([e[0] for e in gaz.entries], normalise)


# ---------------------------------------------------------------- script-independent views
@pytest.mark.parametrize("variants", [
    ["ধানমন্ডি", "Dhanmondi", "Danmondi", "dhanmondi"],
    ["বেড়িবাঁধ", "বেড়িবাধ", "Beribadh", "beribad"],
    ["পানি", "pani", "paani"],
    ["লিক", "leak"],
    ["যাত্রাবাড়ী", "Jatrabari", "jatrabary"],
    ["মতিঝিল", "Motijheel", "Motijhil"],
])
def test_phonetic_key_is_shared_across_scripts_and_spellings(variants):
    assert len({word_key(normalise(v)) for v in variants}) == 1


def test_negation_binds_to_the_negated_concept_in_both_word_orders():
    for t in ("পানি নেই", "pani nai", "no water"):
        assert "WATER__NEG" in concept_tokens(normalise(t)), t
    for t in ("লিক নেই", "no leak"):
        assert "LEAK__NEG" in concept_tokens(normalise(t)), t
    assert concept_tokens(normalise("ধানমন্ডি ২৭ জলাবদ্ধতা না পানি নেই"))[-2:] == ["FLOOD__NEG", "WATER__NEG"]


def test_skeleton_makes_a_transliterated_repost_identical():
    assert skeleton(normalise("ধানমন্ডি ২৭-এ পানি নেই")) == skeleton(normalise("dhanmondi 27 e pani nei"))


# ---------------------------------------------------------------- intent model
def _ensemble(model, texts):
    out = []
    for t, p in zip(texts, model.predict_proba(texts)):
        lex, neg = detect_intents_detail(normalise(t))
        ints, _, _ = intent_model.combine(lex, neg, p)
        out.append(set(ints) - {"unknown"})
    return out


def test_intent_model_beats_lexicon_on_unseen_challenge_set(model):
    texts = [t for t, _ in INTENT_CHALLENGE]
    gold = [y for _, y in INTENT_CHALLENGE]
    lex = [set(detect_intents_detail(normalise(t))[0]) - {"unknown"} for t in texts]
    ens = _ensemble(model, texts)
    lex_acc = sum(a == b for a, b in zip(lex, gold)) / len(gold)
    ens_acc = sum(a == b for a, b in zip(ens, gold)) / len(gold)
    assert ens_acc >= 0.90 and ens_acc >= lex_acc + 0.25, (lex_acc, ens_acc)


def test_bangla_negation_of_leak_is_not_read_as_a_leak(model):
    assert _ensemble(model, ["পানির লাইনে লিক নেই, চাপ কম"]) == [{"low_pressure"}]
    assert detect_intents_detail(normalise("পানির লাইনে লিক নেই, চাপ কম"))[1] == ["leak"]


def test_probabilities_are_calibrated_enough_to_rank(model):
    p = model.predict_proba(["pipe fete pani porche", "thanks for fixing it yesterday"])
    assert p[0]["leak"] > 0.8 and max(p[1].values()) < 0.6


def test_model_retrains_for_a_new_gazetteer_and_learns_its_place_names():
    m = intent_model.get_model(["Shyamoli Ring Road", "শ্যামলী"], normalise)
    assert word_key("shyamoli") in m.loc_keys
    assert "LOC" in concept_tokens(normalise("shamoli te pani nai"), m.loc_keys)


def test_reports_role_falls_back_to_lexicon_if_the_model_fails(engine, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("model store unavailable")
    monkeypatch.setattr(intent_model, "get_model", boom)
    engine.apply_scenario("B")
    d = engine.item("DMA-DHN-003")
    members = [m for c in d["role_outputs"]["reports"]["features"]["clusters"] for m in c["members"]]
    assert members and all(m["nlp_method"] == "lexicon only (model down)" for m in members)
    assert d["mode"] == "verification_first"


# ---------------------------------------------------------------- fuzzy gazetteer
def test_fuzzy_gazetteer_resolves_misspelt_landmarks_and_never_guesses(gaz):
    fz = FuzzyGazetteer(gaz.entries, gaz.ambiguous)
    for text, want in LANDMARK_CHALLENGE:
        assert gaz.match(normalise(text))[0] is None, f"exact matcher should not need fuzz: {text}"
        assert fz.match(normalise(text))[0] == want, text


def test_unhinted_misspelt_report_is_located_by_the_role(engine):
    engine.ingest("citizen_reports",
                  "report_id,ts,channel,text,language,landmark,dma_id_hint,lat,lon,duplicate_of\n"
                  "RPT-F-1,2025-12-01T17:30:00Z,app,jatrabary te pipe fete gese pani nosto,en,,,,,\n", "test")
    jtr = engine.item("DMA-JTR-002")
    m = jtr["role_outputs"]["reports"]["features"]["clusters"][0]["members"][0]
    assert m["loc_method"].startswith("fuzzy gazetteer") and m["intents"] == ["leak"]


# ---------------------------------------------------------------- dedup: reposts vs independent witnesses
@pytest.mark.parametrize("a,b,same", DEDUP_PAIRS)
def test_cross_script_dedup(a, b, same):
    t0 = datetime(2025, 12, 1, 17, tzinfo=timezone.utc)
    channels = ("social", "social") if same else ("app", "call_center")
    reps = []
    for k, (txt, ch) in enumerate(zip((a, b), channels)):
        n = normalise(txt)
        lex = reports.detect_intents_detail(n)[0]
        reps.append({"report_id": f"R{k}", "_t": t0 + timedelta(minutes=5 * k), "_norm": n, "_skel": skeleton(n),
                     "channel": ch, "dma": "DMA-X", "intent": lex[0], "intents": lex, "duplicate_of": None})
    clusters, links = cluster(reps)
    assert (len(clusters) == 1) is same
    if same:
        assert any("another script" in r or "text similarity" in r or "repost" in r for r in links["R1"])
