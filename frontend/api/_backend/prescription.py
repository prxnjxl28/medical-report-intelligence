"""Prescription text explainer. Educational only.

Explains WHAT a medicine is generally for and what the timing codes on
the prescription mean. It NEVER recommends a dose, duration, or a
medicine to take — the dose written by the doctor is not even echoed
back. If a line is unclear, the user is told to ask the doctor/pharmacist.
"""
import re

DISCLAIMER = ("Ye sirf jaankari hai, prescription nahi. Dose, duration aur "
              "timing wahi rakho jo doctor ne likha hai — kuch samajh na aaye "
              "to doctor/pharmacist se poochho, khud se dawai shuru/band mat karo.")

# generic, aliases/brands, purpose (simple), general timing note, cautions
MEDS = [
("Paracetamol", ["paracetamol", "dolo", "crocin", "calpol", "acetaminophen"],
 "Bukhar aur dard kam karne ke liye.",
 "Aam taur par khane ke baad liya jata hai.",
 ["Ek saath dusri paracetamol wali dawai (cold ki goli) mat lo — liver par asar pad sakta hai."]),
("Ibuprofen", ["ibuprofen", "brufen"],
 "Dard, sujan aur bukhar ke liye (NSAID painkiller).",
 "Khane ke baad lo, khaali pet pet kharab kar sakta hai.",
 ["Pet me jalan/ulcer, kidney ya asthma ho to doctor ko batao."]),
("Diclofenac", ["diclofenac", "voveran"],
 "Dard aur sujan ke liye (NSAID painkiller).",
 "Khane ke baad.",
 ["Pet/kidney dikkat ho to doctor ko batao; lambe samay khud se mat lo."]),
("Cetirizine", ["cetirizine", "cetzine"],
 "Allergy — chheenk, khujli, naak behna.",
 "Neend aa sakti hai, isliye aksar raat ko diya jata hai.",
 ["Dawai ke baad gaadi chalane me dhyaan do."]),
("Levocetirizine", ["levocetirizine", "levocet"],
 "Allergy ke liye.",
 "Aksar raat ko; neend aa sakti hai.", ["Gaadi chalane me dhyaan do."]),
("Montelukast", ["montelukast", "montair"],
 "Allergy/asthma me saans ki nali ki sujan kam karne ke liye.",
 "Aksar raat ko sone se pehle.",
 ["Ye turant asar wali inhaler dawai nahi hai."]),
("Omeprazole", ["omeprazole", "omez"],
 "Pet ki acidity/gas (acid kam karta hai).",
 "Aam taur par subah khaali pet, khane se pehle.",
 ["Lambe samay bina salah mat chalao."]),
("Pantoprazole", ["pantoprazole", "pantocid", "pan-d", "pan d"],
 "Acidity/gas, acid kam karta hai.",
 "Aam taur par subah khaali pet, khane se pehle.",
 ["Pan-D me domperidone bhi hota hai — doctor ki salah bina lambe samay mat lo."]),
("Domperidone", ["domperidone", "domstal"],
 "Ulti/mitli aur pet bhari lagne ke liye.",
 "Aam taur par khane se pehle.",
 ["Dil ki dhadkan ki dikkat ho to doctor ko batao."]),
("Ondansetron", ["ondansetron", "emeset", "vomikind"],
 "Ulti rokne ke liye.", "Doctor ke bataye samay par.",
 ["Kabz ho sakta hai."]),
("Metformin", ["metformin", "glycomet"],
 "Diabetes me sugar control ke liye.",
 "Aam taur par khane ke saath/baad, pet kharab kam hota hai.",
 ["Kidney test (creatinine) samay par karwate raho; B12 bhi check hota hai."]),
("Glimepiride", ["glimepiride", "amaryl"],
 "Diabetes me sugar kam karne ke liye.",
 "Aam taur par nashta/khane se pehle.",
 ["Khana miss karne par sugar bahut kam (hypo) ho sakti hai — paseena/kampan ho to turant meetha lo aur doctor ko batao."]),
("Sitagliptin", ["sitagliptin", "januvia"],
 "Diabetes me sugar control ke liye.", "Din me ek baar, khane ke saath ya bina.",
 ["Pet me tez dard ho to doctor ko batao."]),
("Amlodipine", ["amlodipine", "amlong"],
 "High BP control ke liye.", "Roz ek hi samay par.",
 ["Pairon me sujan aa sakti hai; BP dawai khud se band mat karo."]),
("Telmisartan", ["telmisartan", "telma"],
 "High BP (aur kidney protection) ke liye.", "Roz ek hi samay par.",
 ["Pregnancy me nahi liya jata; potassium/creatinine check hota hai."]),
("Losartan", ["losartan", "losar"],
 "High BP ke liye.", "Roz ek hi samay par.",
 ["Pregnancy me nahi liya jata."]),
("Atorvastatin", ["atorvastatin", "atorva", "lipitor"],
 "Cholesterol kam karne, dil ke risk ke liye.", "Aksar raat ko.",
 ["Muscle me tez dard/kamzori ho to doctor ko batao."]),
("Rosuvastatin", ["rosuvastatin", "rosuvas"],
 "Cholesterol kam karne ke liye.", "Roz ek hi samay par.",
 ["Muscle dard ho to doctor ko batao."]),
("Aspirin", ["aspirin", "ecosprin", "disprin"],
 "Khoon patla rakhne (dil/stroke roktham) ya dard ke liye — dose par nirbhar.",
 "Khane ke baad.",
 ["Bleeding risk — surgery/dant nikalwane se pehle doctor ko batao."]),
("Clopidogrel", ["clopidogrel", "clopilet", "plavix"],
 "Khoon ka thakka rokne ke liye (dil/stent ke baad aksar).",
 "Roz ek hi samay par.", ["Khud se band karna khatarnak ho sakta hai."]),
("Azithromycin", ["azithromycin", "azithral", "azee"],
 "Bacterial infection ke liye antibiotic.",
 "Doctor ke bataye din/timing par pura course.",
 ["Viral sardi-jukam me antibiotic kaam nahi karta; course adhoora mat chhodo."]),
("Amoxicillin", ["amoxicillin", "mox"],
 "Bacterial infection ke liye antibiotic.", "Barabar antar par, pura course.",
 ["Penicillin allergy ho to turant batao."]),
("Amoxicillin-Clavulanate", ["augmentin", "amoxicillin clavulanate", "amoxiclav", "clavam"],
 "Bacterial infection ke liye antibiotic combination.",
 "Khane ke saath, pura course.", ["Dast ho sakta hai; penicillin allergy batao."]),
("Cefixime", ["cefixime", "taxim-o", "taxim o"],
 "Bacterial infection ke liye antibiotic.", "Doctor ke bataye samay par, pura course.",
 ["Allergy (rash/saans) ho to turant doctor."]),
("Doxycycline", ["doxycycline", "doxy"],
 "Bacterial infection (kuch bukhar/acne) ke liye antibiotic.",
 "Khane ke baad, khoob paani ke saath; letne se pehle mat lo.",
 ["Dhoop me skin jal sakti hai; doodh/iron ke saath antar rakho."]),
("Salbutamol", ["salbutamol", "levosalbutamol", "asthalin", "ventolin"],
 "Asthma me saans ki nali kholne ke liye (reliever).",
 "Saans phulne par doctor ke bataye tareeke se.",
 ["Baar-baar zaroorat pade to asthma control kharab hai — doctor ko batao."]),
("Levothyroxine", ["levothyroxine", "thyroxine", "thyronorm", "eltroxin"],
 "Thyroid hormone ki kami poori karne ke liye.",
 "Subah khaali pet, khane se 30-60 min pehle; chai/coffee se antar rakho.",
 ["Dose TSH dekh ke doctor hi badalta hai."]),
("Prednisolone", ["prednisolone", "wysolone", "omnacortil"],
 "Sujan/allergy dabane wala steroid.",
 "Aam taur par subah khane ke baad.",
 ["Achanak band mat karo; sugar/BP badh sakta hai."]),
("ORS", ["ors", "oral rehydration", "electral"],
 "Dast/ulti me paani-namak ki kami poori karne ke liye.",
 "Packet ke nirdesh se ghola hua, thoda-thoda peete raho.",
 ["Khoon wala dast, tez bukhar ya peshab band ho to turant doctor."]),
("Cholecalciferol (Vitamin D)", ["cholecalciferol", "vitamin d3", "calcirol", "d-rise"],
 "Vitamin D ki kami ke liye.", "Aksar hafte me ek baar ya doctor ke hisaab se.",
 ["Zyada dose bhi nuksan karti hai — bina test lambe samay mat lo."]),
("Methylcobalamin (B12)", ["methylcobalamin", "mecobalamin", "nurokind", "vitamin b12"],
 "Vitamin B12 ki kami / nerve ke liye.", "Doctor ke bataye samay par.",
 ["Bina kami jaanche lambe samay khud se mat lo; asal wajah (khana/absorption) doctor pakdega."]),
("Ferrous (Iron)", ["ferrous", "iron tablet", "orofer", "livogen"],
 "Iron ki kami/anemia ke liye.", "Khane ke baad; chai/coffee se antar rakho.",
 ["Kaala potty aam hai; kabz ho sakta hai."]),
("Calcium", ["calcium carbonate", "shelcal", "calcium tablet"],
 "Calcium ki kami/haddi ke liye.", "Khane ke baad.",
 ["Kidney stone ka itihaas ho to doctor ko batao."]),
("Hydroxyzine", ["hydroxyzine", "atarax"],
 "Khujli/allergy aur ghabrahat ke liye.", "Neend aati hai — aksar raat ko.",
 ["Gaadi chalane me dhyaan do."]),
("Fexofenadine", ["fexofenadine", "allegra"],
 "Allergy — chheenk, khujli, naak behna.", "Neend aam taur par kam aati hai.",
 ["Phal ke juice ke saath antar rakho, asar kam ho sakta hai."]),
("Aceclofenac", ["aceclofenac", "zerodol"],
 "Dard aur sujan ke liye (NSAID painkiller).", "Khane ke baad.",
 ["Pet/kidney dikkat ho to doctor ko batao."]),
("Etoricoxib", ["etoricoxib", "nucoxia"],
 "Jod/muscle dard ke liye (NSAID).", "Khane ke saath ya bina, doctor ke hisaab se.",
 ["BP/dil ki dikkat ho to doctor ko batao."]),
("Tramadol", ["tramadol", "tramazac"],
 "Tez dard ke liye (majboot painkiller).", "Sirf doctor ke bataye samay tak.",
 ["Neend/chakkar aa sakta hai; aadat pad sakti hai — khud se mat badhao."]),
("Rabeprazole", ["rabeprazole", "razo"],
 "Acidity/gas, acid kam karta hai.", "Aam taur par subah khaali pet.",
 ["Lambe samay bina salah mat chalao."]),
("Esomeprazole", ["esomeprazole", "nexpro"],
 "Acidity/gas, acid kam karta hai.", "Aam taur par khane se pehle.",
 ["Lambe samay bina salah mat chalao."]),
("Sucralfate", ["sucralfate", "sucrafil"],
 "Pet ke ulcer par suraksha parat banata hai.", "Aam taur par khaali pet.",
 ["Dusri dawaiyon se antar rakho, asar kam ho sakta hai."]),
("Dicyclomine", ["dicyclomine", "cyclopam"],
 "Pet marod (spasm) ke dard ke liye.", "Doctor ke bataye samay par.",
 ["Munh sookh sakta hai, neend aa sakti hai."]),
("Metronidazole", ["metronidazole", "metrogyl", "flagyl"],
 "Pet/dant ke kuch infection ke liye antibiotic.", "Khane ke baad, pura course.",
 ["Iske saath alcohol bilkul mat lo — tez ulti ho sakti hai."]),
("Ciprofloxacin", ["ciprofloxacin", "ciplox", "cifran"],
 "Bacterial infection ke liye antibiotic.", "Pura course, barabar antar par.",
 ["Nas (tendon) dard ho to turant doctor; doodh/antacid se antar rakho."]),
("Levofloxacin", ["levofloxacin", "levoflox", "glevo"],
 "Bacterial infection ke liye antibiotic.", "Pura course.",
 ["Nas dard/chakkar ho to doctor ko batao."]),
("Nitrofurantoin", ["nitrofurantoin", "niftas", "furadantin"],
 "Peshab ke infection (UTI) ke liye antibiotic.", "Khane ke saath, pura course.",
 ["Peshab gehra peela/bhoora ho sakta hai — aam hai."]),
("Fluconazole", ["fluconazole", "forcan", "zocon"],
 "Fungal infection ke liye.", "Doctor ke bataye din par.",
 ["Liver dikkat/pregnancy ho to doctor ko batao."]),
("Albendazole", ["albendazole", "zentel"],
 "Pet ke keedo ke liye.", "Aam taur par khane ke baad.",
 ["Pregnancy me doctor se poochhe bina mat lo."]),
("Betahistine", ["betahistine", "vertin"],
 "Chakkar (vertigo) ke liye.", "Khane ke baad.",
 ["Asthma/ulcer ho to doctor ko batao."]),
("Pregabalin", ["pregabalin", "pregaba", "lyrica"],
 "Nerve dard ke liye.", "Neend/chakkar aa sakta hai.",
 ["Achanak band mat karo; gaadi chalane me dhyaan do."]),
("Gabapentin", ["gabapentin", "gabapin"],
 "Nerve dard ke liye.", "Neend aa sakti hai.",
 ["Achanak band mat karo."]),
("Escitalopram", ["escitalopram", "nexito", "stalopam"],
 "Depression/ghabrahat ke liye (SSRI).", "Roz ek hi samay par; asar aane me hafte lagte hain.",
 ["Khud se band mat karo; man me kharab khayal aaye to turant doctor/parivaar ko batao."]),
("Sertraline", ["sertraline", "sertima", "zoloft"],
 "Depression/ghabrahat ke liye (SSRI).", "Roz ek hi samay par.",
 ["Khud se band mat karo."]),
("Clonazepam", ["clonazepam", "clonotril", "rivotril"],
 "Ghabrahat/neend/mirgi ke liye.", "Sirf doctor ke bataye samay tak.",
 ["Aadat pad sakti hai; achanak band karna khatarnak hai."]),
("Ambroxol", ["ambroxol", "ambrodil", "mucolite"],
 "Balagham patla karke khaansi aasan karne ke liye.", "Doctor ke bataye samay par.",
 ["Paani paryapt piyo."]),
("Budesonide", ["budesonide", "budecort"],
 "Asthma/allergy me sujan kam karne wala steroid (inhaler/nebulizer/naak spray).",
 "Roz niyamit — ye bachav wali dawai hai, turant rahat wali nahi.",
 ["Inhaler ke baad kulli karo, munh me fungal infection se bachega."]),
("Fluticasone", ["fluticasone", "flomist", "flixonase"],
 "Naak ki allergy/asthma me sujan kam karne wala steroid spray/inhaler.",
 "Roz niyamit samay par.", ["Inhaler ke baad kulli karo."]),
("Mometasone", ["mometasone", "momate", "nasonex"],
 "Naak ki allergy/skin sujan ke liye steroid spray/cream.",
 "Doctor ke bataye samay tak hi.",
 ["Steroid cream lambe samay/chehre par bina salah mat lagao."]),
("Clotrimazole", ["clotrimazole", "candid"],
 "Fungal infection (dad/khujli) ke liye cream/powder/goli.",
 "Doctor ke bataye din tak lagatar.",
 ["Behtar lagne par beech me band mat karo, wapas aa sakta hai."]),
("Mupirocin", ["mupirocin", "t-bact", "tbact"],
 "Skin ke bacterial infection ke liye ointment.", "Saaf skin par patli parat.",
 ["Aankh me mat lagao."]),
("Permethrin", ["permethrin", "perlice"],
 "Khujli (scabies)/joo ke liye lotion.", "Doctor ke bataye tareeke se pure sharir par.",
 ["Ghar ke sab logo ka ilaaj ek saath hota hai aksar — doctor se poochho."]),
("Tamsulosin", ["tamsulosin", "urimax", "contiflo"],
 "Prostate badhne par peshab aasan karne ke liye.", "Aksar raat ko, ek hi samay par.",
 ["Khade hone par chakkar aa sakta hai — dheere utho."]),
("Dapagliflozin", ["dapagliflozin", "forxiga"],
 "Diabetes (aur kuch dil/kidney haalat) me sugar peshab se nikalne ke liye.",
 "Aam taur par subah.", ["Paani paryapt piyo; peshab ke infection ke lakshan par doctor ko batao."]),
("Empagliflozin", ["empagliflozin", "jardiance"],
 "Diabetes/dil/kidney ke liye sugar peshab se nikalne wali dawai.",
 "Aam taur par subah.", ["Paani paryapt piyo."]),
("Teneligliptin", ["teneligliptin", "tenepure", "ziten"],
 "Diabetes me sugar control ke liye.", "Din me ek baar.",
 ["Pet me tez dard ho to doctor ko batao."]),
("Voglibose", ["voglibose", "volibo", "voglistar"],
 "Khane ke baad sugar badhna kam karne ke liye.", "Khane ke pehle nivala ke saath.",
 ["Gas/pet phoolna aam hai."]),
("Insulin Glargine", ["insulin glargine", "glargine", "lantus", "basalog"],
 "Lambe asar wala insulin — sugar control ke liye injection.",
 "Roz ek hi samay par, doctor ke bataye tareeke se.",
 ["Sugar bahut kam (paseena/kampan) ho to turant meetha lo; dose khud se mat badlo."]),
("Metoprolol", ["metoprolol", "metolar", "betaloc"],
 "BP/dil ki dhadkan control ke liye (beta blocker).", "Roz ek hi samay par.",
 ["Achanak band mat karo; asthma ho to doctor ko batao."]),
("Atenolol", ["atenolol", "aten"],
 "BP/dhadkan control ke liye (beta blocker).", "Roz ek hi samay par.",
 ["Achanak band mat karo."]),
("Ramipril", ["ramipril", "cardace"],
 "High BP/dil ke liye (ACE inhibitor).", "Roz ek hi samay par.",
 ["Sookhi khaansi aa sakti hai; pregnancy me nahi liya jata."]),
("Cilnidipine", ["cilnidipine", "cilacar"],
 "High BP control ke liye.", "Roz ek hi samay par.",
 ["Pairon me sujan aa sakti hai."]),
("Hydrochlorothiazide", ["hydrochlorothiazide", "hctz", "aquazide"],
 "BP ke liye peshab se namak-paani nikalne wali dawai.", "Aam taur par subah.",
 ["Potassium/sodium test samay par karwao."]),
("Furosemide", ["furosemide", "lasix"],
 "Sharir ki sujan/paani nikalne ke liye.", "Aam taur par subah.",
 ["Paani/namak kam ho sakta hai — doctor ke test zaroori."]),
("Warfarin", ["warfarin", "warf"],
 "Khoon patla karne ke liye (thakka rokne).", "Roz ek hi samay par; PT-INR test niyamit.",
 ["Bleeding/chot par turant doctor; hari sabzi ki matra achanak mat badlo."]),
("Rivaroxaban", ["rivaroxaban", "xarelto"],
 "Khoon ka thakka rokne ke liye.", "Doctor ke bataye samay par, khane ke saath aksar.",
 ["Khud se band mat karo; bleeding ho to turant doctor."]),
("Apixaban", ["apixaban", "eliquis"],
 "Khoon ka thakka rokne ke liye.", "Barabar antar par.",
 ["Khud se band mat karo."]),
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
    (r"\b1\s*-\s*0\s*-\s*1\b", "1-0-1 = subah 1, dopahar 0, raat 1"),
    (r"\b1\s*-\s*1\s*-\s*1\b", "1-1-1 = subah, dopahar, raat — teeno samay"),
    (r"\b1\s*-\s*0\s*-\s*0\b", "1-0-0 = sirf subah"),
    (r"\b0\s*-\s*0\s*-\s*1\b", "0-0-1 = sirf raat"),
    (r"\b0\s*-\s*1\s*-\s*0\b", "0-1-0 = sirf dopahar"),
    (r"\bOD\b", "OD = din me ek baar"),
    (r"\bBD\b|\bBID\b", "BD = din me do baar"),
    (r"\bTDS\b|\bTID\b", "TDS = din me teen baar"),
    (r"\bQID\b", "QID = din me chaar baar"),
    (r"\bHS\b", "HS = raat ko sone se pehle"),
    (r"\bSOS\b", "SOS = zaroorat padne par hi (doctor ki shart par)"),
    (r"\bSTAT\b", "STAT = turant ek baar"),
    (r"\bAC\b", "AC = khane se pehle"),
    (r"\bPC\b", "PC = khane ke baad"),
]

_ALIASES = sorted(((a, i) for i, m in enumerate(MEDS) for a in m[1]),
                  key=lambda x: -len(x[0]))
# precompiled once — KB bada hai, har call par compile slow tha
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
            "note": ("Jo dawai yahan nahi mili, uska matlab ye nahi ki wo galat "
                     "hai — naam doctor/pharmacist se confirm karo. "
                     "Dose yahan jaan-boojh kar nahi bataya gaya.")}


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
           "warning": r.get("warning"), "error": r.get("error"),
           "needs_user_confirmation": True,
           "note": ("OCR se nikle dawai ke naam paper prescription se "
                    "mila ke confirm karo — haath ki likhai OCR galat "
                    "padh sakta hai. Naam galat lage to text sudhaar ke "
                    "dobara 'Prescription samjhao' dabao.")}
    if r.get("text"):
        explained = explain_prescription(r["text"])
        out.update(explained)
        # keep upload note first-class; explain note appended
        out["note"] = ("OCR se nikle dawai ke naam paper prescription se "
                       "mila ke confirm karo — haath ki likhai OCR galat "
                       "padh sakta hai. Naam galat lage to text sudhaar ke "
                       "dobara 'Prescription samjhao' dabao. "
                       + explained["note"])
    else:
        out.update({"medicines": [], "count": 0, "disclaimer": DISCLAIMER})
        if not out["warning"] and not out["error"]:
            out["warning"] = ("Photo se text nahi nikla — saaf, seedhi "
                              "photo try karo ya prescription text paste karo.")
    return out
