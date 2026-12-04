"""Hand-labelled NLP challenge sets - EVALUATION ONLY, never used for training.

Written independently of the training templates in intent.py (different words, word order,
misspellings, code-mixing and negation) so the reported accuracy is not a template echo. Used by
tests/test_nlp.py and scripts/validate.py. Labels are sets: a report can carry two intents.
"""

INTENT_CHALLENGE = [
    # no_water
    ("paani ashche na since morning", {"no_water"}),
    ("kal theke ekdom pani nai", {"no_water"}),
    ("tap theke kichu ashe na", {"no_water"}),
    ("কল দিয়ে পানি পড়ে না", {"no_water"}),
    ("no supply since 6am", {"no_water"}),
    ("amader bashay 2 din pani nai", {"no_water"}),
    ("সকাল থেকে পানির লাইন বন্ধ", {"no_water"}),
    ("water supply nai ajke", {"no_water"}),
    ("our building got no water today", {"no_water"}),
    # low_pressure
    ("pressure ta khub weak", {"low_pressure"}),
    ("very weak water flow on 3rd floor", {"low_pressure"}),
    ("presher kom amader goli te", {"low_pressure"}),
    ("চাপ খুবই কম, বালতি ভরতে এক ঘণ্টা", {"low_pressure"}),
    ("pani ashe kintu chap ekdom nai", {"low_pressure"}),
    # leak
    ("pipe theke pani beriye jacche rastay", {"leak"}),
    ("রাস্তায় পাইপ ফেটে পানি নষ্ট হচ্ছে", {"leak"}),
    ("water is leaking from the main", {"leak"}),
    ("main road e boro leak, pani nosto", {"leak"}),
    ("pipe burst hoise near the market", {"leak"}),
    ("lik hocche line e", {"leak"}),
    # waterlogging
    ("road e pani joma hoye ache", {"waterlogging"}),
    ("বৃষ্টির পানি জমে রাস্তা ডুবে গেছে", {"waterlogging"}),
    ("street is flooded after the rain", {"waterlogging"}),
    # quality
    ("pani te durgondho", {"quality"}),
    ("কলের পানিতে গন্ধ আর ময়লা", {"quality"}),
    ("muddy water from tap today", {"quality"}),
    # billing
    ("ei mash e bill onek beshi", {"billing"}),
    ("my water bill doubled this month", {"billing"}),
    ("মিটারে ভুল রিডিং দেখাচ্ছে", {"billing"}),
    # negation: the negated claim must not be read
    ("there is no leak just low pressure", {"low_pressure"}),
    ("পানির লাইনে লিক নেই, চাপ কম", {"low_pressure"}),
    ("flood na, pani nai", {"no_water"}),
    ("pani moyla na, shudhu pressure kom", {"low_pressure"}),
    # two intents in one report
    ("pipe fete geche, ekhon pani nai", {"leak", "no_water"}),
    ("pressure low and water is dirty", {"low_pressure", "quality"}),
    # vague / not a complaint
    ("plz help us", {"vague"}),
    ("thanks for fixing it yesterday", set()),
    ("office address ta ki", set()),
]

# (text, expected DMA or None) against the official gazetteer + DMA names
LANDMARK_CHALLENGE = [
    ("Danmondi 27 e pani nai", "DMA-DHN-003"),
    ("beribad e chap kom", "DMA-GUL-014"),
    ("jatrabary te pipe fete gese", "DMA-JTR-002"),
    ("mirpur10 no water", "DMA-MDP-007"),
    ("Motijhil office para", "DMA-MOT-012"),
    ("উত্তরা ৭ নম্বর সেক্টর পানি নাই", "DMA-UTT-011"),
    ("Mohammodpur e pani nai", "DMA-GUL-014"),
    ("jonson road leak", "DMA-BRD-005"),
    ("pallobi te pani kom", "DMA-MDP-019"),
    ("kadamtoli pani nai", "DMA-JTR-002"),
    ("Dhanmndi rd 27", "DMA-DHN-003"),
    ("মিরপুর এ পানি নাই", None),          # 'Mirpur' spans two DMAs -> must not guess
    ("pani nai since morning", None),
    ("low pressure please help", None),
    ("road 5 pipe leak", None),
]

# (a, b, same_witness?) - pairs posted within minutes in the same DMA
DEDUP_PAIRS = [
    ("ধানমন্ডি ২৭-এ পানি নেই", "dhanmondi 27 e pani nei", True),          # transliterated repost
    ("বেড়িবাঁধে পানি আসে না", "beribadhe pani ase na", True),
    ("চাপ একদম কম", "low pressure dhanmondi", False),                    # same claim, different words
]
