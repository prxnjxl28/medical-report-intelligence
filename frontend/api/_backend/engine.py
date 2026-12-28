"""Rule engine + report-text parser. Educational, not diagnosis."""
import re
from kb import PARAMS, get_range

DISCLAIMER = ("This is an educational explanation, not a diagnosis. "
              "Possible reasons are listed — please confirm with a doctor. "
              "The reference range printed on your report takes priority.")

def assess(pid, value, ref_low=None, ref_high=None,
           age=None, sex=None, pregnant=False):
    p = PARAMS[pid]
    kb_lo, kb_hi, profile = get_range(pid, age, sex, pregnant)
    lo = ref_low if ref_low is not None else kb_lo
    hi = ref_high if ref_high is not None else kb_hi
    v = float(value)
    if p["crit_low"] is not None and v <= p["crit_low"]:
        status, sev = "critical_low", "critical"
    elif p["crit_high"] is not None and v >= p["crit_high"]:
        status, sev = "critical_high", "critical"
    elif lo is not None and v < lo:
        status = "low"
        sev = "borderline" if v >= lo - abs(lo) * 0.1 else "attention"
    elif hi is not None and v > hi:
        status = "high"
        sev = "borderline" if v <= hi + abs(hi) * 0.1 else "attention"
    else:
        status, sev = "normal", "normal"
    reasons = (p["low_reasons"] if status.endswith("low") else
               p["high_reasons"] if status.endswith("high") else [])
    return {**{k: p[k] for k in ("id","name","category","unit","meaning","control")},
            "value": v, "ref_low": lo, "ref_high": hi,
            "range_profile": profile if ref_low is None and ref_high is None else "printed",
            "status": status, "severity": sev, "possible_reasons": reasons,
            "urgent": sev == "critical"}

def analyze(values, age=None, sex=None, pregnant=False):
    """values: {param_id: number} or {param_id: {value, ref_low, ref_high}}
    age/sex/pregnant refine KB ranges; printed ref range still wins."""
    cards, skipped = [], []
    for pid, raw in values.items():
        if pid not in PARAMS:
            skipped.append(pid); continue
        if isinstance(raw, dict):
            cards.append(assess(pid, raw["value"], raw.get("ref_low"),
                                raw.get("ref_high"), age, sex, pregnant))
        else:
            cards.append(assess(pid, raw, age=age, sex=sex, pregnant=pregnant))
    order = {"critical": 0, "attention": 1, "borderline": 2, "normal": 3}
    cards.sort(key=lambda c: order[c["severity"]])
    counts = {s: sum(1 for c in cards if c["severity"] == s) for s in order}
    return {"cards": cards, "counts": counts, "skipped": skipped,
            "disclaimer": DISCLAIMER,
            "urgent": [c["name"] for c in cards if c["urgent"]]}

# longest alias first so "fasting blood sugar" beats "blood sugar"
_ALIASES = sorted(((a, pid) for pid, p in PARAMS.items() for a in p["aliases"]),
                  key=lambda x: -len(x[0]))
_PATTERNS = [(pid, re.compile(r"(?<![a-z])" + re.escape(a) + r"s?(?![a-z])", re.I))
             for a, pid in _ALIASES]
# Numbers may use Western (12,500 / 150,000) or Indian (1,50,000) grouping.
_NUM = re.compile(r"(?<![\d.,])[-+]?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?(?!\d)")
_NEGATIVE_OK = {"base_excess", "dexa_tscore"}

def _norm_unit(u):
    u = (u or "").lower().replace("µ", "u").replace("μ", "u")
    u = u.replace("²", "2").replace("³", "3").replace("°", "")
    return re.sub(r"[\s.]", "", u).replace("gm/", "g/").replace("gms/", "g/")

# (expected unit, reported unit) -> factor into the KB unit. Generic only
# where the conversion does not depend on the analyte.
_UNIT_FACTOR = {
    ("g/dl", "g/l"): 0.1, ("g/dl", "g%"): 1,
    ("mg/dl", "g/l"): 100, ("mg/dl", "mg/l"): 0.1, ("mg/dl", "mg%"): 1,
    ("mg/l", "mg/dl"): 10, ("mg/l", "ug/ml"): 1, ("mg/l", "g/l"): 1000,
    ("ng/ml", "ug/l"): 1, ("ng/ml", "ng/l"): 0.001,
    ("ng/ml", "ug/ml"): 1000, ("ng/ml", "mg/l"): 1000,
    ("pg/ml", "ng/l"): 1, ("ug/dl", "ug/l"): 0.1, ("ug/dl", "ng/ml"): 0.1,
    ("ng/dl", "ng/l"): 0.1, ("ng/dl", "pg/ml"): 0.1,
    ("ng/l", "ng/ml"): 1000, ("ug/l", "ng/ml"): 1, ("ug/g", "mg/kg"): 1,
    ("u/l", "iu/l"): 1, ("u/ml", "iu/ml"): 1, ("u/ml", "ku/l"): 1,
    ("iu/ml", "u/ml"): 1, ("uiu/ml", "miu/l"): 1, ("uiu/ml", "iu/l"): 1000,
    ("miu/ml", "iu/l"): 1, ("miu/ml", "miu/l"): 0.001,
    ("miu/ml", "iu/ml"): 1000, ("meq/l", "mmol/l"): 1,
    ("mmol/l", "umol/l"): 0.001, ("umol/l", "mmol/l"): 1000,
    ("nmol/l", "pmol/l"): 0.001, ("nmol/l", "umol/l"): 1000,
    ("pmol/l", "nmol/l"): 1000, ("mosm/kg", "mmol/kg"): 1,
    ("/ul", "cells/ul"): 1, ("/ul", "/cumm"): 1, ("/ul", "cells/cumm"): 1,
    ("/ul", "/mm3"): 1, ("/ul", "cells/mm3"): 1, ("/ul", "/l"): 1e-6,
    ("cells/ul", "/ul"): 1, ("cells/ul", "/cumm"): 1,
    ("cells/ul", "/mm3"): 1, ("cells/ul", "/l"): 1e-6,
    ("lakh/ul", "/ul"): 1e-5, ("lakh/ul", "/cumm"): 1e-5,
    ("lakh/ul", "cells/ul"): 1e-5, ("lakh/ul", "lakh/cumm"): 1,
    ("lakh/ul", "lakhs/ul"): 1, ("lakh/ul", "/l"): 1e-11,
    ("million/ul", "/ul"): 1e-6, ("million/ul", "/cumm"): 1e-6,
    ("million/ul", "cells/ul"): 1e-6, ("million/ul", "million/cumm"): 1,
    ("million/ul", "mill/cumm"): 1, ("million/ul", "/l"): 1e-12,
    ("million/ml", "/ml"): 1e-6, ("million/ml", "cells/ml"): 1e-6,
    ("%", "percent"): 1, ("ratio", "%"): 0.01,
    ("mmhg", "kpa"): 7.50062, ("cm", "mm"): 0.1, ("mm", "cm"): 10,
    ("kg", "lb"): 0.4536, ("kg", "lbs"): 0.4536, ("g", "kg"): 1000,
    ("ml", "l"): 1000, ("sec", "seconds"): 1, ("sec", "secs"): 1,
    ("min", "minutes"): 1, ("min", "mins"): 1, ("min", "hr"): 60,
    ("mg/day", "g/day"): 1000, ("mg/g", "ug/mg"): 1,
    ("copies/ml", "copies/l"): 0.001,
}
# "Thousands per microlitre" spellings used by many labs.
for _u in ("thou/ul", "thou/cumm", "thou/mm3", "k/ul", "k/cumm", "k/mm3",
           "thousand/ul", "thousand/cumm"):
    _UNIT_FACTOR[("/ul", _u)] = _UNIT_FACTOR[("cells/ul", _u)] = 1000
    _UNIT_FACTOR[("lakh/ul", _u)] = 0.01
# Analyte-specific conversions (molar-mass dependent), reported -> KB unit.
_PID_FACTOR = {}
def _pid_factor(pids, unit, factor):
    for pid in pids: _PID_FACTOR[(pid, unit)] = factor
_glucose = ("fbs", "ppbs", "rbs", "ogtt_1hr", "ogtt_2hr", "mean_glucose",
            "csf_glucose", "urine_glucose")
_pid_factor(_glucose, "mmol/l", 18.016)
_pid_factor(("chol", "ldl", "hdl", "non_hdl", "remnant_chol", "sdldl",
             "apoa1", "apob"), "mmol/l", 38.67)
_pid_factor(("tg",), "mmol/l", 88.57)
_pid_factor(("creatinine", "urine_creatinine"), "umol/l", 1 / 88.4)
_pid_factor(("creatinine", "urine_creatinine"), "mmol/l", 11.312)
_pid_factor(("urea",), "mmol/l", 6.006)
_pid_factor(("uric",), "umol/l", 1 / 59.48)
_pid_factor(("uric",), "mmol/l", 16.81)
_pid_factor(("bilirubin", "direct_bilirubin", "indirect_bilirubin"),
            "umol/l", 1 / 17.1)
_pid_factor(("calcium", "corrected_calcium", "ionized_calcium"),
            "mmol/l", 4.008)
_pid_factor(("calcium", "corrected_calcium", "ionized_calcium"),
            "meq/l", 2.004)
_pid_factor(("magnesium",), "mmol/l", 2.43)
_pid_factor(("magnesium",), "meq/l", 1.215)
_pid_factor(("phosphate",), "mmol/l", 3.097)
_pid_factor(("iron", "tibc"), "umol/l", 5.585)
_pid_factor(("vitd",), "nmol/l", 1 / 2.496)
_pid_factor(("b12",), "pmol/l", 1.355)
_pid_factor(("active_b12",), "pg/ml", 0.738)
_pid_factor(("folate",), "nmol/l", 1 / 2.266)
_pid_factor(("testosterone",), "nmol/l", 28.84)
_pid_factor(("free_testosterone",), "pmol/l", 1 / 3.47)
_pid_factor(("estradiol",), "pmol/l", 1 / 3.671)
_pid_factor(("progesterone",), "nmol/l", 1 / 3.18)
_pid_factor(("cortisol",), "nmol/l", 1 / 27.59)
_pid_factor(("ft4",), "pmol/l", 1 / 12.87)
_pid_factor(("ft3",), "pmol/l", 1 / 1.536)
_pid_factor(("t4",), "nmol/l", 1 / 12.87)
_pid_factor(("t3",), "nmol/l", 1 / 1.536)
_pid_factor(("prolactin",), "miu/l", 1 / 21.2)
_pid_factor(("fasting_insulin", "pp_insulin"), "pmol/l", 1 / 6.945)
_pid_factor(("pth",), "pmol/l", 9.43)
_pid_factor(("aldosterone",), "pmol/l", 1 / 27.74)
_pid_factor(("amh",), "pmol/l", 1 / 7.14)
_pid_factor(("acth",), "pmol/l", 4.54)
_pid_factor(("dheas",), "umol/l", 36.85)
_pid_factor(("androstenedione",), "nmol/l", 28.6)
_pid_factor(("ohp17",), "nmol/l", 33.05)
_pid_factor(("lactate",), "mg/dl", 1 / 9.01)
_pid_factor(("beta_hydroxybutyrate",), "mg/dl", 1 / 10.41)
_pid_factor(("vitamin_e",), "umol/l", 1 / 23.22)
_pid_factor(("vitamin_a",), "umol/l", 28.65)
_pid_factor(("zinc",), "umol/l", 6.54)
_pid_factor(("copper",), "umol/l", 6.35)
_pid_factor(("selenium",), "nmol/l", 1 / 12.66)
_pid_factor(("lead",), "umol/l", 20.72)
_pid_factor(("mercury",), "nmol/l", 1 / 4.985)
_pid_factor(("uacr", "urine_pcr"), "mg/mmol", 8.84)
_pid_factor(("waist", "neck_circ"), "inch", 2.54)
_pid_factor(("waist", "neck_circ"), "inches", 2.54)
_pid_factor(("efw",), "lb", 453.6); _pid_factor(("efw",), "lbs", 453.6)
_pid_factor(("qtc", "pr_interval", "qrs_duration"), "sec", 1000)
_pid_factor(("pef",), "l/sec", 60)
_pid_factor(("six_min_walk",), "ft", 0.3048)
_KNOWN_UNITS = ({_norm_unit(p["unit"]) for p in PARAMS.values()}
                | {u for _, u in _UNIT_FACTOR} | {u for _, u in _PID_FACTOR}
                | {"mmol/l", "umol/l", "nmol/l", "pmol/l", "mmol/mol",
                   "g/l", "mg/l", "ug/l", "ng/l", "iu/l", "kpa", "c", "f",
                   "cells/l", "feu", "ddu", "mg/mmol", "g/mol"})
_WORD_MULT = {"thousand": 1e3, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5,
              "million": 1e6, "crore": 1e7}
_UNIT_RE = re.compile(
    r"^\s*(/[A-Za-z0-9µμ%°²³]+(?:\s+[A-Za-z]+)?"
    r"|[A-Za-zµμ%°][A-Za-z0-9µμ%°²³]*(?:\s*/\s*[A-Za-z0-9µμ%°²³.]+){0,2})")

def _read_value(pid, rest):
    """Result value from text after the param name, in the KB unit, or None
    if unsure: bracketed text and reference ranges are never the result,
    and a reported unit with no known conversion is skipped, not guessed."""
    # Bracketed text is a reference range / note, never the result.
    cleaned = rest
    for _ in range(3):
        stripped = re.sub(r"\([^)]*\)|\[[^\]]*\]|\{[^}]*\}", " ", cleaned)
        if stripped == cleaned: break
        cleaned = stripped
    m = _NUM.search(cleaned)
    if not m:
        return None
    prefix = cleaned[:m.start()].lower()
    if re.search(r"\b(ref|reference|normal|range|expected|desirable|"
                 r"cut[- ]?off|up to|less than|more than|below|above)\b",
                 prefix) or "<" in prefix or ">" in prefix:
        return None  # a range/limit is printed before any result
    token = m.group(0)
    int_part = token.lstrip("+-").split(".")[0]
    if "," in int_part:
        groups = int_part.split(",")
        western = len(groups[0]) <= 3 and all(len(g) == 3 for g in groups[1:])
        indian = (len(groups[-1]) == 3 and len(groups[0]) <= 2
                  and all(len(g) == 2 for g in groups[1:-1]))
        if not (western or indian):
            return None  # malformed grouping: could be a decimal comma
    tail = cleaned[m.end():]
    if re.match(r"[,\.]\d", tail):
        return None  # e.g. 12,50 or 1.2.3 — ambiguous, skip
    # A number joined to another by - / to is a range; by / or : a ratio
    # (BP is handled separately). A second dash means "value - ref range".
    range_m = re.match(r"\s*(?:-|–|—|to)\s*[-+]?\d[\d,]*(?:\.\d+)?", tail)
    if range_m and not re.match(r"\s*(?:-|–|—)\s*\d",
                                tail[range_m.end():]):
        return None
    expected = _norm_unit(PARAMS[pid]["unit"])
    if re.match(r"\s*[/:]\s*\d", tail) and not _norm_unit(
            tail.strip()).startswith(expected):
        return None  # ratio, unless it is the unit itself (/100 WBC)
    value = float(token.replace(",", ""))
    if value < 0 and pid not in _NEGATIVE_OK:
        value = -value  # leading dash is a separator, e.g. "Hb -10.2"
    # Scale: "12.5 x10^3/µL", "4.5 ×10⁶/L", "1.5 lakh", "150 thousand".
    exp = re.match(r"\s*(?:x|×|\*)?\s*10\s*(?:\^|[-−])?\s*([0-9⁰¹²³⁴⁵⁶⁷⁸⁹])",
                   tail, re.I)
    if exp and ("x" in tail[:exp.end()].lower() or "×" in tail[:exp.end()]
                or "*" in tail[:exp.end()] or "^" in tail[:exp.end()]):
        digit = exp.group(1).translate(str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789"))
        value *= 10 ** int(digit); tail = tail[exp.end():]
    else:
        word = re.match(r"\s*(thousand|lakhs?|lac|million|crore)\b",
                        tail, re.I)
        if word:
            value *= _WORD_MULT[word.group(1).lower()]
            tail = tail[word.end():]
    unit_m = _UNIT_RE.match(tail)
    unit = _norm_unit(unit_m.group(1)) if unit_m else ""
    if not unit or unit == expected or unit.startswith(expected + "/"):
        return round(value, 6)
    factor = _PID_FACTOR.get((pid, unit), _UNIT_FACTOR.get((expected, unit)))
    if factor is not None:
        return round(value * factor, 6)
    if pid == "hba1c" and unit == "mmol/mol":
        return round(0.09148 * value + 2.152, 6)
    if pid == "temp" and unit == "c":
        return round(value * 9 / 5 + 32, 6)
    if unit in _KNOWN_UNITS:
        return None  # real unit, no known conversion: skip, don't guess
    return round(value, 6)  # flag/note word after the value (Low, High, Hour, ...)

def parse_report_details(text):
    """Extract {param_id: value} from pasted/OCR'd report text.
    User must confirm values before trusting (OCR can err)."""
    found, sources, used_lines = {}, {}, set()
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for pid, pat in _PATTERNS:
        if pid in found:
            continue
        for i, ln in enumerate(lines):
            if i in used_lines:
                continue
            m = pat.search(ln)
            if not m:
                continue
            value = _read_value(pid, ln[m.end():])
            used_lines.add(i)  # this line belongs to this param either way
            if value is not None:
                found[pid] = value; sources[pid] = ln; break
            # rejected (range/bracket/unit): keep looking on later lines
    # BP written as 128/84; bracketed readings are reference text, skip them
    plain = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", text)
    m = re.search(r"(?<!\d)(\d{2,3})\s*/\s*(\d{2,3})(?!\d)", plain)
    if m and ("bp" in plain.lower() or "blood pressure" in plain.lower()):
        line = next((ln for ln in lines if m.group(0) in ln), m.group(0))
        if "bp_sys" not in found: found["bp_sys"] = float(m.group(1)); sources["bp_sys"] = line
        if "bp_dia" not in found: found["bp_dia"] = float(m.group(2)); sources["bp_dia"] = line
    return {"values": found, "sources": sources}

def parse_report_text(text):
    return parse_report_details(text)["values"]
