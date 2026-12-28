"""Prescription text explainer. Educational only.

Explains WHAT a medicine is generally for and what the timing codes on
the prescription mean. It NEVER recommends a dose, duration, or a
medicine to take — the dose written by the doctor is not even echoed
back. If a line is unclear, the user is told to ask the doctor/pharmacist.
"""
import re

DISCLAIMER = ("This is information only, not a prescription. Keep the dose, duration and "
              "timing exactly as your doctor wrote them — if anything is unclear, "
              "ask your doctor or pharmacist, and do not start or stop any medicine on your own.")

# generic, aliases/brands, purpose (simple), general timing note, cautions
MEDS = [
("Paracetamol", ["paracetamol", "dolo", "crocin", "calpol", "acetaminophen"],
 "For reducing fever and pain.",
 "Usually taken after food.",
 ["Do not take another paracetamol-containing medicine (such as a cold tablet) at the same time — the liver may be affected."]),
("Ibuprofen", ["ibuprofen", "brufen"],
 "For pain, swelling and fever (NSAID painkiller).",
 "Take after food; on an empty stomach it may upset the stomach.",
 ["Tell your doctor if you have stomach burning or ulcer, kidney problems, or asthma."]),
("Diclofenac", ["diclofenac", "voveran"],
 "For pain and swelling (NSAID painkiller).",
 "After food.",
 ["Tell your doctor if you have stomach or kidney problems; do not take it on your own for a long time."]),
("Cetirizine", ["cetirizine", "cetzine"],
 "Allergy — sneezing, itching, runny nose.",
 "Sleepiness may occur, so it is often given at night.",
 ["Take care when driving after taking this medicine."]),
("Levocetirizine", ["levocetirizine", "levocet"],
 "For Allergy.",
 "Usually at night; sleepiness may occur.", ["Take care when driving."]),
("Montelukast", ["montelukast", "montair"],
 "For reducing airway inflammation in allergy and asthma.",
 "Usually at night, before bed.",
 ["This is not a fast-acting inhaler medicine."]),
("Omeprazole", ["omeprazole", "omez"],
 "Stomach acidity/gas (reduces acid).",
 "Usually in the morning on an empty stomach, before food.",
 ["Do not continue it for a long time without medical advice."]),
("Pantoprazole", ["pantoprazole", "pantocid", "pan-d", "pan d"],
 "Acidity/gas, reduces acid.",
 "Usually in the morning on an empty stomach, before food.",
 ["Pan-D also contains domperidone — do not take it for a long time without your doctor's advice."]),
("Domperidone", ["domperidone", "domstal"],
 "For vomiting and nausea and a feeling of stomach fullness.",
 "Usually before food.",
 ["If heartbeat problems, tell your doctor."]),
("Ondansetron", ["ondansetron", "emeset", "vomikind"],
 "For preventing vomiting.", "At the time your doctor advised.",
 ["Constipation may occur."]),
("Metformin", ["metformin", "glycomet"],
 "For blood sugar control in diabetes.",
 "Usually with or after food; stomach upset is less.",
 ["Kidney test (creatinine) on time keep getting done keep; B12 is also checked."]),
("Glimepiride", ["glimepiride", "amaryl"],
 "For lowering blood sugar in diabetes.",
 "Usually breakfast/before food.",
 ["Blood sugar can drop too low (hypo) if you miss a meal — take something sweet at once and tell your doctor if you have sweating or shakiness."]),
("Sitagliptin", ["sitagliptin", "januvia"],
 "For blood sugar control in diabetes.", "Once a day, with or without food.",
 ["Tell your doctor if you have severe stomach pain."]),
("Amlodipine", ["amlodipine", "amlong"],
 "For high BP control.", "At the same time every day.",
 ["Swelling in the feet may occur; do not stop BP medicine on your own."]),
("Telmisartan", ["telmisartan", "telma"],
 "For high BP (and kidney protection).", "At the same time every day.",
 ["It is not taken during pregnancy; potassium and creatinine are checked."]),
("Losartan", ["losartan", "losar"],
 "For high BP.", "At the same time every day.",
 ["It is not taken during pregnancy."]),
("Atorvastatin", ["atorvastatin", "atorva", "lipitor"],
 "For lowering cholesterol and heart risk.", "Usually at night.",
 ["Tell your doctor if you have severe muscle pain or weakness."]),
("Rosuvastatin", ["rosuvastatin", "rosuvas"],
 "For lowering cholesterol.", "At the same time every day.",
 ["If muscle pain, tell your doctor."]),
("Aspirin", ["aspirin", "ecosprin", "disprin"],
 "For keeping the blood thin (heart or stroke prevention) or for pain — depending on why it was prescribed.",
 "After food.",
 ["Bleeding risk — tell your doctor before surgery or tooth extraction."]),
("Clopidogrel", ["clopidogrel", "clopilet", "plavix"],
 "For preventing blood clots (often after heart treatment or a stent).",
 "At the same time every day.", ["Stopping it on your own can be dangerous."]),
("Azithromycin", ["azithromycin", "azithral", "azee"],
 "Antibiotic for bacterial infection.",
 "Complete the full course on the days and timing your doctor advised.",
 ["Antibiotics do not work for a viral cold; do not leave the course incomplete."]),
("Amoxicillin", ["amoxicillin", "mox"],
 "Antibiotic for bacterial infection.", "At evenly spaced times, the full course.",
 ["If Penicillin allergy, tell your doctor at once."]),
("Amoxicillin-Clavulanate", ["augmentin", "amoxicillin clavulanate", "amoxiclav", "clavam"],
 "Antibiotic combination for bacterial infection.",
 "With food; complete the full course.", ["Diarrhoea may occur; penicillin tell your doctor about any allergy."]),
("Cefixime", ["cefixime", "taxim-o", "taxim o"],
 "Antibiotic for bacterial infection.", "At the time your doctor advised, the full course.",
 ["See a doctor at once if you get an allergy rash or breathing trouble."]),
("Doxycycline", ["doxycycline", "doxy"],
 "Antibiotic for bacterial infection (some fever/acne).",
 "After food, with plenty of water; do not take it before lying down.",
 ["Skin may burn in sunlight; keep a gap from milk and iron."]),
("Salbutamol", ["salbutamol", "levosalbutamol", "asthalin", "ventolin"],
 "For opening the airways in asthma (reliever).",
 "When breathless, as your doctor directed.",
 ["If it is needed again and again, asthma control is poor — tell your doctor."]),
("Levothyroxine", ["levothyroxine", "thyroxine", "thyronorm", "eltroxin"],
 "For replacing missing thyroid hormone.",
 "In the morning on an empty stomach, well before food; keep a gap from tea and coffee.",
 ["Only your doctor changes it, based on TSH."]),
("Prednisolone", ["prednisolone", "wysolone", "omnacortil"],
 "A steroid that suppresses swelling and allergy.",
 "Usually in the morning after food.",
 ["Do not stop it suddenly; blood sugar and BP may rise."]),
("ORS", ["ors", "oral rehydration", "electral"],
 "For replacing lost fluid and salt in diarrhoea or vomiting.",
 "Mixed as directed on the packet, sipped a little at a time.",
 ["See a doctor at once for bloody diarrhoea, high fever, or if passing urine stops."]),
("Cholecalciferol (Vitamin D)", ["cholecalciferol", "vitamin d3", "calcirol", "d-rise"],
 "For vitamin D deficiency.", "Usually once a week or as directed by your doctor.",
 ["Too much can also cause harm — do not take it for a long time without testing."]),
("Methylcobalamin (B12)", ["methylcobalamin", "mecobalamin", "nurokind", "vitamin b12"],
 "For vitamin B12 deficiency or nerves.", "At the time your doctor advised.",
 ["Do not take it on your own for a long time without testing for deficiency; your doctor will find the underlying cause (food or absorption)."]),
("Ferrous (Iron)", ["ferrous", "iron tablet", "orofer", "livogen"],
 "For iron deficiency/anemia.", "Keep a gap from after food; tea/coffee.",
 ["Black stools are common; constipation may occur."]),
("Calcium", ["calcium carbonate", "shelcal", "calcium tablet"],
 "For calcium deficiency or bones.", "After food.",
 ["Tell your doctor if you have a history of kidney stones."]),
("Hydroxyzine", ["hydroxyzine", "atarax"],
 "For itching/allergy and anxiety.", "It causes sleepiness — usually at night.",
 ["Take care when driving."]),
("Fexofenadine", ["fexofenadine", "allegra"],
 "Allergy — sneezing, itching, runny nose.", "It usually causes little sleepiness.",
 ["Keep a gap from fruit juice; the effect may be reduced."]),
("Aceclofenac", ["aceclofenac", "zerodol"],
 "For pain and swelling (NSAID painkiller).", "After food.",
 ["If stomach or kidney problems, tell your doctor."]),
("Etoricoxib", ["etoricoxib", "nucoxia"],
 "For joint/muscle pain (NSAID).", "With or without food, as directed by your doctor.",
 ["If BP/heart problems, tell your doctor."]),
("Tramadol", ["tramadol", "tramazac"],
 "For severe pain (strong painkiller).", "Only for as long as your doctor advised.",
 ["Sleepiness or dizziness may occur; it can be habit-forming — do not increase it on your own."]),
("Rabeprazole", ["rabeprazole", "razo"],
 "Acidity/gas, reduces acid.", "Usually in the morning on an empty stomach.",
 ["Do not continue it for a long time without medical advice."]),
("Esomeprazole", ["esomeprazole", "nexpro"],
 "Acidity/gas, reduces acid.", "Usually before food.",
 ["Do not continue it for a long time without medical advice."]),
("Sucralfate", ["sucralfate", "sucrafil"],
 "It forms a protective layer over a stomach ulcer.", "Usually on an empty stomach.",
 ["Keep a gap from other medicines; their effect may be reduced."]),
("Dicyclomine", ["dicyclomine", "cyclopam"],
 "For stomach cramps (spasm) pain.", "At the time your doctor advised.",
 ["Dry mouth and sleepiness may occur."]),
("Metronidazole", ["metronidazole", "metrogyl", "flagyl"],
 "Antibiotic for some stomach or tooth infections.", "After food; complete the full course.",
 ["Do not drink alcohol at all with this — severe vomiting may occur."]),
("Ciprofloxacin", ["ciprofloxacin", "ciplox", "cifran"],
 "Antibiotic for bacterial infection.", "Complete the full course, at evenly spaced times.",
 ["See a doctor at once for tendon pain; keep a gap from milk and antacids."]),
("Levofloxacin", ["levofloxacin", "levoflox", "glevo"],
 "Antibiotic for bacterial infection.", "Complete the full course.",
 ["Tell your doctor if you have tendon pain or dizziness."]),
("Nitrofurantoin", ["nitrofurantoin", "niftas", "furadantin"],
 "Antibiotic for urine infection (UTI).", "With food; complete the full course.",
 ["Dark yellow or brown urine may occur — this is common."]),
("Fluconazole", ["fluconazole", "forcan", "zocon"],
 "For fungal infection.", "On the day(s) your doctor advised.",
 ["If liver problems or pregnancy, tell your doctor."]),
("Albendazole", ["albendazole", "zentel"],
 "For stomach worms.", "Usually after food.",
 ["Do not take it in pregnancy without asking your doctor."]),
("Betahistine", ["betahistine", "vertin"],
 "For dizziness (vertigo).", "After food.",
 ["Tell your doctor if you have asthma or an ulcer."]),
("Pregabalin", ["pregabalin", "pregaba", "lyrica"],
 "For nerve pain.", "Sleepiness or dizziness may occur.",
 ["Do not stop it suddenly; take care when driving."]),
("Gabapentin", ["gabapentin", "gabapin"],
 "For nerve pain.", "Sleepiness may occur.",
 ["Do not stop it suddenly."]),
("Escitalopram", ["escitalopram", "nexito", "stalopam"],
 "For Depression/anxiety (SSRI).", "At the same time every day; it takes weeks to work.",
 ["Do not stop it on your own; tell your doctor or family at once if you have harmful thoughts."]),
("Sertraline", ["sertraline", "sertima", "zoloft"],
 "For Depression/anxiety (SSRI).", "At the same time every day.",
 ["Do not stop it on your own."]),
("Clonazepam", ["clonazepam", "clonotril", "rivotril"],
 "For anxiety/sleepiness/epilepsy.", "Only for as long as your doctor advised.",
 ["It can be habit-forming; stopping it suddenly is dangerous."]),
("Ambroxol", ["ambroxol", "ambrodil", "mucolite"],
 "For thinning phlegm to make coughing easier.", "At the time your doctor advised.",
 ["Drink enough water."]),
("Budesonide", ["budesonide", "budecort"],
 "In asthma and allergy a steroid that reduces swelling (inhaler/nebulizer/nose spray).",
 "Regularly every day — this is a preventive medicine, not for immediate relief.",
 ["Rinse your mouth after using the inhaler to prevent fungal infection in the mouth."]),
("Fluticasone", ["fluticasone", "flomist", "flixonase"],
 "A steroid spray or inhaler that reduces inflammation in nasal allergy and asthma.",
 "At the same time every day.", ["Rinse your mouth after using the inhaler."]),
("Mometasone", ["mometasone", "momate", "nasonex"],
 "Steroid spray/cream for nasal allergy/skin inflammation.",
 "For as long as your doctor advised only.",
 ["Do not apply steroid cream for a long time or on the face without advice."]),
("Clotrimazole", ["clotrimazole", "candid"],
 "Cream/powder/tablet for fungal infection (ringworm/itching).",
 "Continuously for as many days as your doctor advised.",
 ["Do not stop midway when it feels better; it can come back."]),
("Mupirocin", ["mupirocin", "t-bact", "tbact"],
 "Ointment for bacterial skin infection.", "Apply a thin layer on clean skin.",
 ["Do not apply it in the eye."]),
("Permethrin", ["permethrin", "perlice"],
 "Lotion for scabies/lice.", "As your doctor directed over the whole body.",
 ["Everyone at home is often treated at the same time — ask your doctor."]),
("Tamsulosin", ["tamsulosin", "urimax", "contiflo"],
 "For making it easier to pass urine with an enlarged prostate.", "Usually at night, at the same time.",
 ["Dizziness on standing up may occur — get up slowly."]),
("Dapagliflozin", ["dapagliflozin", "forxiga"],
 "For removing sugar through urine in diabetes (and some heart or kidney conditions).",
 "Usually in the morning.", ["Drink enough water; tell your doctor if you have symptoms of a urine infection."]),
("Empagliflozin", ["empagliflozin", "jardiance"],
 "A medicine that removes sugar through urine, for diabetes, heart and kidney conditions.",
 "Usually in the morning.", ["Drink enough water."]),
("Teneligliptin", ["teneligliptin", "tenepure", "ziten"],
 "For blood sugar control in diabetes.", "Once a day.",
 ["Tell your doctor if you have severe stomach pain."]),
("Voglibose", ["voglibose", "volibo", "voglistar"],
 "For reducing the rise in blood sugar after food.", "With the first bite of food.",
 ["Gas/bloating is common."]),
("Insulin Glargine", ["insulin glargine", "glargine", "lantus", "basalog"],
 "Long-acting insulin — an injection for blood sugar control.",
 "At the same time every day, as your doctor directed.",
 ["Take something sweet at once if blood sugar drops too low (sweating or shakiness); do not change the dose on your own."]),
("Metoprolol", ["metoprolol", "metolar", "betaloc"],
 "For BP/heartbeat control (beta blocker).", "At the same time every day.",
 ["If do not stop it suddenly; asthma, tell your doctor."]),
("Atenolol", ["atenolol", "aten"],
 "For BP/heartbeat control (beta blocker).", "At the same time every day.",
 ["Do not stop it suddenly."]),
("Ramipril", ["ramipril", "cardace"],
 "For high BP and heart (ACE inhibitor).", "At the same time every day.",
 ["A dry cough may occur; it is not taken during pregnancy."]),
("Cilnidipine", ["cilnidipine", "cilacar"],
 "For high BP control.", "At the same time every day.",
 ["Swelling in the feet may occur."]),
("Hydrochlorothiazide", ["hydrochlorothiazide", "hctz", "aquazide"],
 "A medicine for BP that removes salt and water through urine.", "Usually in the morning.",
 ["Get potassium and sodium tested regularly."]),
("Furosemide", ["furosemide", "lasix"],
 "For removing swelling and fluid from the body.", "Usually in the morning.",
 ["Fluid and salt levels may drop — your doctor's tests are needed."]),
("Warfarin", ["warfarin", "warf"],
 "For thinning the blood (preventing clots).", "At the same time every day; regular PT-INR tests are needed.",
 ["See a doctor at once for bleeding or injury; do not suddenly change how much green vegetable you eat."]),
("Rivaroxaban", ["rivaroxaban", "xarelto"],
 "For preventing blood clots.", "At the time your doctor advised, usually with food.",
 ["Do not stop it on your own; see a doctor at once if there is bleeding."]),
("Apixaban", ["apixaban", "eliquis"],
 "For preventing blood clots.", "At evenly spaced times.",
 ["Do not stop it on your own."]),
]

try:
    from meds_extra import EXTRA_MEDS
    MEDS = MEDS + EXTRA_MEDS
except ImportError:  # prescription.py copied alone — core list still works
    pass
try:
    from meds_extra2 import EXTRA2_MEDS
    MEDS = MEDS + EXTRA2_MEDS
except ImportError:
    pass

# timing codes doctors write -> plain meaning (explaining, not prescribing)
TIMING_CODES = [
    (r"\b1\s*-\s*0\s*-\s*1\b", "1-0-1 = 1 in the morning, 0 at midday, 1 at night"),
    (r"\b1\s*-\s*1\s*-\s*1\b", "1-1-1 = morning, midday and night — all three times"),
    (r"\b1\s*-\s*0\s*-\s*0\b", "1-0-0 = morning only"),
    (r"\b0\s*-\s*0\s*-\s*1\b", "0-0-1 = night only"),
    (r"\b0\s*-\s*1\s*-\s*0\b", "0-1-0 = midday only"),
    (r"\bOD\b", "OD = once a day"),
    (r"\bBD\b|\bBID\b", "BD = twice a day"),
    (r"\bTDS\b|\bTID\b", "TDS = three times a day"),
    (r"\bQID\b", "QID = four times a day"),
    (r"\bHS\b", "HS = at night, before bed"),
    (r"\bSOS\b", "SOS = only when needed (as your doctor advised)"),
    (r"\bSTAT\b", "STAT = once, immediately"),
    (r"\bAC\b", "AC = before food"),
    (r"\bPC\b", "PC = after food"),
]

_ALIASES = sorted(((a, i) for i, m in enumerate(MEDS) for a in m[1]),
                  key=lambda x: -len(x[0]))
# precompiled once — the KB is large, compiling on every call was slow
_PATTERNS = [(a, i, re.compile(r"(?<![a-z])" + re.escape(a) + r"(?![a-z])", re.I))
             for a, i in _ALIASES]


def explain_prescription(text: str) -> dict:
    """Find known medicines in prescription text and explain purpose +
    timing codes. Dose numbers are deliberately not echoed/recommended."""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    found, seen = [], set()
    claimed = {}  # line_no -> [(start, end)] spans already matched by a
    # longer alias, so "Taxim-O" does not also list Cefotaxime ("taxim")
    # and combo inhalers do not also list the single steroid.
    for alias, idx, pat in _PATTERNS:
        if idx in seen:
            continue
        for ln_no, ln in enumerate(lines):
            m = pat.search(ln)
            if m and any(m.start() < e and s < m.end()
                         for s, e in claimed.get(ln_no, [])):
                continue
            if m:
                claimed.setdefault(ln_no, []).append((m.start(), m.end()))
                generic, _, purpose, timing, cautions = MEDS[idx]
                codes = [label for rx, label in TIMING_CODES
                         if re.search(rx, ln, re.I)]
                found.append({"_line": ln_no, "medicine": generic, "matched_as": alias,
                              "purpose": purpose, "general_timing": timing,
                              "timing_codes_on_prescription": codes,
                              "cautions": cautions})
                seen.add(idx)
                break
    found.sort(key=lambda m: m.pop("_line"))  # prescription line order
    return {"medicines": found, "count": len(found),
            "disclaimer": DISCLAIMER,
            "note": ("If a medicine is not listed here, that does not mean it is wrong — "
                     "confirm the name with your doctor or pharmacist. "
                     "The dose is deliberately not stated here.")}


# --- Handwriting OCR recovery -------------------------------------------
# Handwritten prescriptions OCR badly: "Paracetamol" comes back as
# "Paracetarnol", "Pantocid" as "Pantocld". Exact matching then finds
# nothing and the feature is useless. So near-miss tokens are matched
# fuzzily against every known medicine name/alias (515 medicines) and
# returned as SUGGESTIONS ONLY — never auto-applied, never explained
# until the user confirms the name against the paper prescription.
# A wrong medicine explained confidently is worse than no answer, so
# ambiguous near-misses (two different medicines almost equally close)
# are flagged and both options shown for the user to pick.
import difflib

_RX_STOPWORDS = {
    "tablet", "tablets", "capsule", "capsules", "syrup", "drops", "cream",
    "ointment", "injection", "morning", "night", "evening", "afternoon",
    "after", "before", "food", "daily", "twice", "thrice", "doctor",
    "patient", "name", "date", "days", "weeks", "week", "month", "take",
    "with", "water", "empty", "stomach", "advice", "review", "follow",
    "apply", "times", "time", "only", "when", "needed", "continue",
    "stop", "start", "dose", "dosage", "strength", "total", "quantity",
    "signature", "hospital", "clinic", "address", "phone", "years",
    "male", "female", "diagnosis", "complaint", "history", "allergy",
}


def _ocr_normalise(word: str) -> str:
    """Fold common handwriting-OCR confusions for comparison only."""
    w = re.sub(r"[^a-z]", "", (word or "").lower())
    # rn->m and vv->w are classic handwriting confusions. cl->d is NOT
    # folded: it would corrupt real names containing "cl" (paracetamol).
    w = w.replace("rn", "m").replace("vv", "w")
    return w


# (normalised alias, display alias, medicine index) — single-word aliases
# for token matching, plus joined multi-word aliases for bigram matching.
_FUZZY_SINGLE = []
_FUZZY_MULTI = []
_EXACT_TOKENS = set()
for _i, _m in enumerate(MEDS):
    for _a in _m[1] + [_m[0]]:
        _parts = [p for p in re.split(r"[^a-z]+", _a.lower()) if p]
        if len(_parts) == 1 and len(_parts[0]) >= 4:
            _FUZZY_SINGLE.append((_ocr_normalise(_parts[0]), _a, _i))
            _EXACT_TOKENS.add(_parts[0])
        elif len(_parts) > 1:
            _FUZZY_MULTI.append((_ocr_normalise("".join(_parts)), _a, _i))
_FUZZY_SINGLE = sorted(set(_FUZZY_SINGLE))
_FUZZY_MULTI = sorted(set(_FUZZY_MULTI))


def _similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    # Length gate first: difflib on 1,500+ aliases per token is fine,
    # but skipping hopeless lengths keeps it fast on long OCR text.
    if abs(len(a) - len(b)) > max(2, len(b) // 3):
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def _threshold(length: int) -> float:
    if length <= 5:
        return 0.80
    if length <= 8:
        return 0.78
    return 0.74


def _best_matches(norm: str, candidates):
    """Best fuzzy score per medicine, sorted desc."""
    best = {}
    for alias_norm, alias, idx in candidates:
        score = _similarity(norm, alias_norm)
        if score >= _threshold(len(norm)) and score > best.get(idx, (0,))[0]:
            best[idx] = (score, alias)
    return sorted(((s, a, i) for i, (s, a) in best.items()), reverse=True)


def suggest_medicines(text: str) -> dict:
    """Near-miss medicine-name suggestions for handwriting-OCR text.

    Returns suggestions the user must confirm one by one; nothing here
    is explained or applied automatically. Exact matches are skipped
    (explain_prescription already handles those)."""
    suggestions, seen = [], set()
    for ln_no, ln in enumerate((text or "").splitlines()):
        tokens = re.findall(r"[A-Za-z][A-Za-z\-']*", ln)
        units = [(t,) for t in tokens]
        units += [(tokens[i], tokens[i + 1]) for i in range(len(tokens) - 1)]
        for unit in units:
            read_as = " ".join(unit)
            joined = "".join(unit).lower()
            if len(joined) < 4 or joined in _EXACT_TOKENS:
                continue
            if len(unit) == 1 and joined in _RX_STOPWORDS:
                continue
            if any(u.lower() in _RX_STOPWORDS for u in unit):
                continue
            norm = _ocr_normalise(joined)
            ranked = _best_matches(
                norm, _FUZZY_SINGLE if len(unit) == 1 else _FUZZY_MULTI)
            if not ranked:
                continue
            score, alias, idx = ranked[0]
            # Exact only after OCR-normalisation (Paracetarnol ->
            # paracetamol) is the strongest possible suggestion; raw
            # exact matches were already skipped above.
            key = (read_as.lower(), idx)
            if key in seen:
                continue
            seen.add(key)
            ambiguous = len(ranked) > 1 and ranked[1][0] >= score - 0.03 \
                and ranked[1][2] != idx
            # Text to insert when the user confirms: the generic name,
            # unless the explainer only knows it by an alias (4 of 515).
            generic = MEDS[idx][0]
            use_text = generic if any(
                pat.search(generic) for a, i, pat in _PATTERNS if i == idx
            ) else alias
            suggestions.append({
                "read_as": read_as,
                "line": ln_no,
                "suggestion": generic,
                "use_text": use_text,
                "matched_alias": alias,
                "confidence": round(score, 3),
                "ambiguous": bool(ambiguous),
                "alternatives": [MEDS[i][0] for s, a, i in ranked[1:3]]
                if ambiguous else [],
                "needs_confirmation": True,
            })
    # A bigram suggestion covering a token beats a single-token guess
    # on the same line (e.g. "amoxicillin clavulanate" over "amoxicillin").
    suggestions.sort(key=lambda s: -s["confidence"])
    return {
        "suggestions": suggestions[:20],
        "count": len(suggestions[:20]),
        "note": ("Handwriting can be misread. These are possible medicine "
                 "names only — confirm each one against the paper "
                 "prescription before explaining. If none matches, ask "
                 "your doctor or pharmacist; do not guess a medicine."),
    }


def explain_prescription_upload(data: bytes, filename: str = "") -> dict:
    """Prescription photo/PDF -> OCR/text extraction -> explain.

    Returns extracted text + explained medicines, but ALWAYS with
    needs_user_confirmation: OCR (especially handwriting) can misread
    medicine names, so the user must verify every name against the
    paper prescription before trusting the explanation. Dose is
    never echoed (see explain_prescription)."""
    from extract import extract_upload
    r = extract_upload(data, filename)
    out = {"ok": r.get("ok", False), "kind": r.get("kind"),
           "method": r.get("method"), "text": r.get("text", ""),
           "code": r.get("code"), "file_deleted": True, "stored": False,
           "warning": r.get("warning"), "error": r.get("error"),
           "needs_user_confirmation": True,
           "note": ("Check the medicine names read by OCR against the paper "
                    "prescription and confirm them — OCR can misread handwriting. "
                    "If a name looks wrong, correct the text and "
                    "press 'Explain prescription' again.")}
    if r.get("text"):
        explained = explain_prescription(r["text"])
        out.update(explained)
        # keep upload note first-class; explain note appended
        out["note"] = ("Check the medicine names read by OCR against the paper "
                       "prescription and confirm them — OCR can misread handwriting. "
                       "If a name looks wrong, correct the text and "
                       "press 'Explain prescription' again. "
                       + explained["note"])
    else:
        out.update({"medicines": [], "count": 0, "disclaimer": DISCLAIMER})
        if not out["warning"] and not out["error"]:
            out["warning"] = ("No text could be read from the photo. Please try a clear, "
                              "straight, well-lit photo, or paste the prescription text.")
            out["code"] = out.get("code") or "no_text_found"
    return out
