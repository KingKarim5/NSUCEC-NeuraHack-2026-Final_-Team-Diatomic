// Interface language (English / Bangla) for navigation and section headings.
// Evidence sentences stay in the language the platform generated them in; the Bangla operator
// alert on every area page is the full Bangla explanation.
const BN = {
  "Command": "কমান্ড",
  "Live map": "লাইভ মানচিত্র",
  "Triage": "অগ্রাধিকার",
  "Cases": "কেস",
  "Crews": "দল",
  "Citizen voice": "নাগরিক কণ্ঠ",
  "Scenarios": "পরিস্থিতি",
  "Areas to act on": "পদক্ষেপ দরকার",
  "Need a human check": "মানুষের যাচাই দরকার",
  "Citizen reports": "নাগরিক অভিযোগ",
  "Suspected loss": "সম্ভাব্য অপচয়",
  "Crews free now": "এখন খালি দল",
  "Triage queue": "অগ্রাধিকার তালিকা",
  "Latest signals": "সর্বশেষ সংকেত",
  "Crews on shift": "শিফটে থাকা দল",
  "Most likely cause": "সম্ভাব্য প্রধান কারণ",
  "Why we think so": "কেন এমন মনে হচ্ছে",
  "Recommended next step": "পরবর্তী নিরাপদ পদক্ষেপ",
  "Case": "কেস",
  "Night flow": "রাতের প্রবাহ",
  "Water balance": "পানির হিসাব",
  "Who is affected": "কারা প্রভাবিত",
  "What drives the rank": "র‍্যাঙ্কের কারণ",
  "Your call": "আপনার সিদ্ধান্ত",
  "Keep in mind": "মনে রাখুন",
  "Operator alert (Bangla)": "অপারেটর সতর্কবার্তা",
  "Pressure & field work": "চাপ ও মাঠের কাজ",
  "Search areas": "এলাকা খুঁজুন",
  "Data as of": "তথ্য হালনাগাদ",
  "Live": "লাইভ",
};

export function makeT(lang) {
  return (s) => (lang === "bn" && BN[s]) || s;
}
