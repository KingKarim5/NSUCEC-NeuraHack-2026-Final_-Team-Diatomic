"""Template explanations bound to stored evidence fields (no free text generation, no invented readings).

Produces an English priority card and a Bangla operator alert. Every number comes from a
role output; if a field is missing the sentence is dropped.
"""
from .util import DHAKA, fmt_dur, hours_between, parse_ts, to_bn_digits

BN_CONF = {"high": "উচ্চ", "medium": "মাঝারি", "low": "কম"}
BN_STEP = {
    "acoustic": "শব্দ শনাক্তকারী যন্ত্র দিয়ে পাইপে লিক আছে কি না যাচাই করতে মাঠে দল পাঠানো (খননের আগে যাচাই)",
    "verify_reports": "দল পাঠানোর আগে অভিযোগকারীদের সাথে যোগাযোগ করে ও চাপ মেপে যাচাই করা",
    "artifact_review": "মাঠে দল পাঠানোর আগে বিলিং ব্যাচ ও মিটার রিডিং পর্যালোচনা করা",
    "degraded_leak": "সেন্সরের তথ্য হালনাগাদ নয়, তাই মাঠে গিয়ে চাপ ও লিক যাচাই করা",
    "degraded_hold": "আগে চাপ সেন্সরের তথ্য প্রবাহ ঠিক করা; তথ্য হালনাগাদ না হওয়া পর্যন্ত সিদ্ধান্ত স্থগিত",
    "monitor_demand": "চাহিদা বৃদ্ধির ধরন; আপাতত পর্যবেক্ষণ চালিয়ে যাওয়া",
    "monitor": "পর্যবেক্ষণ চালিয়ে যাওয়া",
    "manual": "সমন্বয়কারীর হাতে-কলমে পর্যালোচনা",
}
BN_CAUSE = {
    "leak": "পাইপে লিক / ফাটল",
    "billing_artifact": "বিলিং / মিটার রিডিংয়ের ত্রুটি",
    "demand_surge": "চাহিদা বৃদ্ধি (গরম / বেশি ব্যবহার)",
    "sensor_fault": "সেন্সর / তথ্য প্রবাহের সমস্যা",
    "supply_interruption": "স্থানীয় সরবরাহ বিঘ্ন (ভালভ / পাম্প)",
    "rumor": "একই পোস্টের পুনরাবৃত্তি (বাস্তব ঘটনা নিশ্চিত নয়)",
}


def card(item, as_of):
    tf = item.get("role_outputs", {}).get("temporal", {}).get("features", {})
    rf = item.get("role_outputs", {}).get("reports", {}).get("features", {})
    hf = item.get("role_outputs", {}).get("hydraulic", {}).get("features", {})
    imp = item.get("role_outputs", {}).get("impact", {}).get("features", {})
    ev = []
    if tf.get("night_flow_pct") is not None:
        ev.append(f"{tf['night_flow_pct']:+.0%} night flow vs 28d baseline")
    if rf.get("raw_count"):
        ev.append(f"{rf['raw_count']} reports ({rf['unique_clusters']} independent) in 48h")
    for w in hf.get("open_work_orders", []):
        ev.append(f"{w} open")
    impact = []
    if item.get("nrw_band_kl_day"):
        b = item["nrw_band_kl_day"]
        impact.append(f"suspected NRW band {b[0]}-{b[1]} kL/day")
    impact += imp.get("near_sites", [])
    caveat = "; ".join(item.get("caveats", [])[:2]) or "none"
    if item.get("frozen_at"):
        caveat += f" (rank inputs frozen {item['frozen_at'][11:16]}Z)"
    lines = [
        f"PRIORITY CASE: {item['dma_id']} | Rank #{item['rank']} | Priority {item['priority']:.0f} | "
        f"Confidence {item['confidence']:.2f} ({item['confidence_label']})"
        + (" | REVIEW REQUIRED" if item["review_required"] else ""),
        f"Pattern: {item['headline']}",
    ] + ([f"Differential: {_differential(item['diagnosis'])}"] if item.get("diagnosis") else []) + [
        f"Evidence: {'; '.join(ev) or 'none'}",
        f"Impact: {'; '.join(impact) or 'no critical site flagged'}",
        f"Next step: {item['next_step']['action']}",
        f"Caveat: {caveat}",
    ]
    return "\n".join(lines)


def _differential(d):
    return " | ".join(f"{h['label']} {h['p']:.2f}" for h in d["hypotheses"][:3] if h["p"] >= 0.03)


def bangla_alert(item, ctx):
    tf = item.get("role_outputs", {}).get("temporal", {}).get("features", {})
    rf = item.get("role_outputs", {}).get("reports", {}).get("features", {})
    hf = item.get("role_outputs", {}).get("hydraulic", {}).get("features", {})
    lm = next((l for l in ctx.landmarks if l["dma_id"] == item["dma_id"]), None)
    area = (lm["aliases"].split("|")[0] if lm else item["name"])
    s = []
    if rf.get("raw_6h"):
        s.append(f"{area} এলাকায় গত ৬ ঘণ্টায় পানি সরবরাহ নিয়ে {to_bn_digits(rf['raw_6h'])}টি অভিযোগ এসেছে "
                 f"(পুনরাবৃত্তি বাদে স্বতন্ত্র {to_bn_digits(rf['unique_clusters'])}টি)।")
    elif rf.get("raw_count"):
        s.append(f"{area} এলাকায় গত ৪৮ ঘণ্টায় {to_bn_digits(rf['raw_count'])}টি অভিযোগ এসেছে।")
    pct = tf.get("night_flow_pct")
    if pct is not None and abs(pct) >= 0.05 and not tf.get("billing_artifact"):
        word = "বেশি" if pct > 0 else "কম"
        s.append(f"{item['dma_id']} এলাকায় রাতে পানির প্রবাহ স্বাভাবিকের চেয়ে {to_bn_digits(round(abs(pct) * 100))}% {word}।")
    elif pct is not None and not tf.get("billing_artifact"):
        s.append(f"{item['dma_id']} এলাকায় রাতের প্রবাহ ও মিটারের হিসাব স্বাভাবিক সীমায় আছে।")
    if tf.get("billing_artifact"):
        s.append(f"{item['dma_id']} এলাকায় বিলিং ব্যাচের কারণে মিটারের হিসাব বেড়েছে, কিন্তু সরবরাহ বাড়েনি - "
                 "এটি সম্ভবত তথ্যগত ত্রুটি, লিক নয়।")
    if tf.get("demand_surge") and tf.get("nf_uplift"):
        s.append("চাহিদা বৃদ্ধি (গরম) ও সম্ভাব্য লিক - দুটি কারণ একসাথে থাকতে পারে।")
    if hf.get("frozen_at"):
        lag = hours_between(parse_ts(hf["frozen_at"]), ctx.as_of)
        mins = to_bn_digits(int(round(lag * 60)))
        state = "বন্ধ (অফলাইন)" if hf.get("feed_status") == "offline" else "হালনাগাদ হচ্ছে না"
        s.append(f"পানির চাপ মাপার সেন্সরের তথ্য {state}; শেষ তথ্য {mins} মিনিট আগের।")
    if tf.get("late_hours"):
        s.append(f"এই এলাকার সর্বশেষ মিটার তথ্য {to_bn_digits(int(round(tf['late_hours'])))} ঘণ্টা পুরোনো; "
                 "নতুন তথ্য আসেনি।")
    if item["mode"] == "verification_first":
        s.append("মিটার ও চাপের তথ্য স্বাভাবিক, তাই এটি যাচাই না করে নিশ্চিত বলা যাচ্ছে না।")
    d = item.get("diagnosis")
    if d and d["top"] in BN_CAUSE:
        s.append(f"সম্ভাব্য প্রধান কারণ: {BN_CAUSE[d['top']]} (সম্ভাবনা {to_bn_digits(round(d['top_p'] * 100))}%)।")
    s.append(f"তাই এই মূল্যায়নের ওপর আস্থা {BN_CONF[item['confidence_label']]}।")
    s.append(f"পরবর্তী নিরাপদ পদক্ষেপ: {BN_STEP.get(item['next_step']['key'], BN_STEP['monitor'])}।")
    if item["review_required"]:
        s.append("মানুষের পর্যালোচনা প্রয়োজন - স্বয়ংক্রিয়ভাবে দল পাঠানো হবে না।")
    return " ".join(s)


def local_time(ts):
    return parse_ts(ts).astimezone(DHAKA).strftime("%d %b %H:%M") + " BST"


__all__ = ["card", "bangla_alert", "local_time", "fmt_dur"]
