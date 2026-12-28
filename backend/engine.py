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
    # A printed range wins exactly, including one-sided limits
    # ("SGPT 22.7 <50"): the missing side stays open instead of
    # silently falling back to the KB range.
    if ref_low is not None or ref_high is not None:
        lo, hi = ref_low, ref_high
    else:
        lo, hi = kb_lo, kb_hi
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
    if sev == "attention" and (ref_low is not None or ref_high is not None) \
            and (kb_lo is None or v >= kb_lo) \
            and (kb_hi is None or v <= kb_hi):
        # Outside the printed range but inside the typical KB range
        # (e.g. absolute basophils 0 vs printed 20-100/µL): flag it
        # as borderline, not attention. Printed status is unchanged.
        sev = "borderline"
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
    from rag import explain_card  # lazy: rag imports kb/prescription
    for c in cards:
        c["rag"] = explain_card(c)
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
# A digit glued to a letter or backslash is part of a name/escape, never a
# result: "FT3" must not yield TSH=3, "\052" must not yield 52.
_NUM = re.compile(r"(?<![\d.,A-Za-z\\])[-+]?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?(?!\d)")

_PDF_OCTAL = re.compile(r"\\([0-7]{1,3})")

def _clean_pdf_escapes(text):
    """Decode literal PDF escapes that survived extraction/paste
    (\\050='(', \\051=')', \\052='*', \\054=',', \\055='-', \\056='.')
    so their digits can never be read as lab values. Defence in depth:
    extract.py already decodes these in PDF literal strings."""
    text = _PDF_OCTAL.sub(lambda m: chr(int(m.group(1), 8) & 0xFF), text)
    return text.replace("\\(", "(").replace("\\)", ")")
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
    # SI count units printed by many labs: 169 x10^9/L platelets is
    # 1.69 lakh/uL; 4.92 x10^12/L RBC is 4.92 million/uL.
    ("lakh/ul", "10^9/l"): 0.01, ("lakh/ul", "10^12/l"): 10,
    ("million/ul", "10^12/l"): 1, ("million/ul", "10^9/l"): 0.001,
    ("/ul", "10^9/l"): 1000, ("cells/ul", "10^9/l"): 1000,
    ("/ul", "10^3/ul"): 1000, ("cells/ul", "10^3/ul"): 1000,
    ("lakh/ul", "10^3/ul"): 0.01, ("million/ul", "10^6/ul"): 1,
    # pdftotext flattens the superscript: 10^9/L -> "109/L".
    ("lakh/ul", "109/l"): 0.01, ("lakh/ul", "1012/l"): 10,
    ("million/ul", "1012/l"): 1, ("million/ul", "109/l"): 0.001,
    ("/ul", "109/l"): 1000, ("cells/ul", "109/l"): 1000,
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
    r"^\s*(10\^\d{1,2}\s*/\s*[A-Za-zµμ]+"
    r"|/[A-Za-z0-9µμ%°²³]+(?:\s+[A-Za-z]+)?"
    r"|[A-Za-zµμ%°][A-Za-z0-9µμ%°²³]*(?:\s*/\s*[A-Za-z0-9µμ%°²³.]+){0,2})")

_INTERVAL_PIDS = {"urine_pus", "urine_epithelial", "urine_rbc"}
_RANGE_NUM = r"[-+]?\d[\d,]*(?:\.\d+)?"
_TWO_SIDED = re.compile(
    rf"(?<![\d.,A-Za-z\\])({_RANGE_NUM})\s*(?:-|–|—|\x96|\x97|to)\s*"
    rf"({_RANGE_NUM})(?!\d)", re.I)
_ONE_SIDED = re.compile(
    rf"(<=|>=|<|>|≤|≥)\s*=?\s*({_RANGE_NUM})(?!\d)")
_LABELLED_RANGE = re.compile(
    r"\b(sufficiency|desirable|normal(?:\s+range)?|"
    r"reference(?:\s+range)?|expected(?:\s+range)?)\b", re.I)
_BAD_BAND = re.compile(
    r"\b(deficiency|insufficiency|toxicity|borderline|high|low)\b", re.I)


def _range_number(token):
    return float(token.replace(",", ""))


def _printed_range_from(text):
    """Printed reference range in text after a result, as raw
    (ref_low, ref_high, end_index). Labelled normal/sufficiency/
    desirable bands win; deficiency/toxicity/borderline bands are
    never mistaken for the normal range. One-sided limits such as
    '<50' give only ref_high."""
    if not text:
        return None, None, 0
    label = _LABELLED_RANGE.search(text[:140])
    if label:
        seg = text[label.end():label.end() + 60]
        m = _TWO_SIDED.search(seg)
        if m:
            return (_range_number(m.group(1)), _range_number(m.group(2)),
                    label.end() + m.end())
        m = _ONE_SIDED.search(seg)
        if m:
            value = _range_number(m.group(2))
            if m.group(1) in ("<", "<=", "≤"):
                return None, value, label.end() + m.end()
            return value, None, label.end() + m.end()
    for pattern in (_TWO_SIDED, _ONE_SIDED):
        for m in pattern.finditer(text[:140]):
            prefix = text[max(0, m.start() - 32):m.start()]
            if _BAD_BAND.search(prefix):
                continue  # e.g. "Deficiency <20" is not the normal range
            if pattern is _TWO_SIDED:
                return (_range_number(m.group(1)),
                        _range_number(m.group(2)), m.end())
            value = _range_number(m.group(2))
            if m.group(1) in ("<", "<=", "≤"):
                return None, value, m.end()
            return value, None, m.end()
    return None, None, 0


def _known_unit_at(text):
    text = (text or "").lstrip(" \t)]}*:;,")
    si = re.match(r"(10\^\d{1,2}\s*/\s*[A-Za-zµμ]+|10(?:9|12)/L)\b",
                  text, re.I)
    if si:
        return _norm_unit(si.group(1))
    unit_m = _UNIT_RE.match(text)
    if unit_m and _norm_unit(unit_m.group(1)) in _KNOWN_UNITS:
        return _norm_unit(unit_m.group(1))
    return ""


def _converter(pid, unit, raw_value):
    """Function converting reported-unit numbers into the KB unit, or
    None when the unit is real but has no known conversion (skip,
    never guess). The same converter is applied to the printed
    range so value and range stay in the same unit."""
    expected = _norm_unit(PARAMS[pid]["unit"])
    if not unit or unit == expected or unit.startswith(expected + "/"):
        return lambda x: x
    factor = _PID_FACTOR.get((pid, unit), _UNIT_FACTOR.get((expected, unit)))
    if factor is not None:
        if unit.startswith("10^") or unit in ("109/l", "1012/l"):
            # Some labs print a plain count (WBC 5700, range
            # 4000-10000) beside a 10^9/L unit. If the raw value
            # already sits in the KB range and the converted one is
            # wildly outside it, keep raw value and raw range.
            lo, hi, _p = get_range(pid)
            converted = raw_value * factor
            if lo is not None and hi is not None \
                    and lo * 0.2 <= raw_value <= hi * 5 \
                    and not (lo * 0.05 <= converted <= hi * 20):
                return lambda x: x
        return lambda x: x * factor
    if pid == "hba1c" and unit == "mmol/mol":
        return lambda x: 0.09148 * x + 2.152
    if pid == "temp" and unit == "c":
        return lambda x: x * 9 / 5 + 32
    if unit in _KNOWN_UNITS:
        return None
    return lambda x: x  # flag/note word after the value (Low, High, ...)


def _read_value_details(pid, rest):
    """Result value + printed reference range from text after the
    param name, converted into the KB unit, or None if unsure:
    bracketed text and reference ranges are never the result, and a
    reported unit with no known conversion is skipped, not guessed.
    Urine microscopy counts printed as an interval (Pus Cells 2-3)
    use the midpoint; the source line still shows the interval."""
    # Bracketed text is a reference range / note, never the result.
    # Blank it at the same length so positions still align with rest
    # and a bracketed printed range can be recovered from rest.
    cleaned = rest
    for _ in range(3):
        stripped = re.sub(r"\([^)]*\)|\[[^\]]*\]|\{[^}]*\}",
                          lambda m: " " * len(m.group(0)), cleaned)
        if stripped == cleaned:
            break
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
    tail = rest[m.end():]
    tail_clean = cleaned[m.end():]
    if re.match(r"[,\.]\d", tail_clean):
        return None  # e.g. 12,50 or 1.2.3 — ambiguous, skip
    value = float(token.replace(",", ""))
    if value < 0 and pid not in _NEGATIVE_OK:
        value = -value  # leading dash is a separator, e.g. "Hb -10.2"
    # Urine microscopy interval result: "Pus Cells 2-3 0-5 /hpf".
    interval = None
    if pid in _INTERVAL_PIDS:
        interval = re.match(
            r"\s*(?:-|–|—|\x96|\x97)\s*([-+]?\d[\d,]*(?:\.\d+)?)(?!\d)",
            tail_clean)
        if interval:
            other = float(interval.group(1).replace(",", ""))
            value = (value + other) / 2
            tail = tail[interval.end():]
            tail_clean = tail_clean[interval.end():]
    if not interval:
        # A number joined to another by - / to is a range; by / or :
        # a ratio (BP is handled separately). A second dash means
        # "value - ref range".
        range_m = re.match(r"\s*(?:-|–|—|to)\s*[-+]?\d[\d,]*(?:\.\d+)?",
                           tail_clean)
        if range_m and not re.match(r"\s*(?:-|–|—)\s*\d",
                                    tail_clean[range_m.end():]):
            return None
        expected = _norm_unit(PARAMS[pid]["unit"])
        if re.match(r"\s*[/:]\s*\d", tail_clean) and not _norm_unit(
                tail_clean.strip()).startswith(expected):
            return None  # ratio, unless it is the unit itself (/100 WBC)
    # Scale: "12.5 x10^3/µL", "4.5 ×10⁶/L", "1.5 lakh", "150 thousand".
    exp = re.match(r"\s*(?:x|×|\*)?\s*10\s*(?:\^|[-−])?\s*([0-9⁰¹²³⁴⁵⁶⁷⁸⁹])",
                   tail_clean, re.I)
    # "x10^9/L" is a scale; bare "10^9/L" is the unit itself (handled
    # by _UNIT_FACTOR), not a multiplier on the printed value.
    if exp and ("x" in tail_clean[:exp.end()].lower()
                or "×" in tail_clean[:exp.end()]
                or "*" in tail_clean[:exp.end()]):
        digit = exp.group(1).translate(
            str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789"))
        value *= 10 ** int(digit)
        tail = tail[exp.end():]
        tail_clean = tail_clean[exp.end():]
    else:
        word = re.match(r"\s*(thousand|lakhs?|lac|million|crore)\b",
                        tail_clean, re.I)
        if word:
            value *= _WORD_MULT[word.group(1).lower()]
            tail = tail[word.end():]
            tail_clean = tail_clean[word.end():]
    # Flag between value and range: "Absolute Basophil Count 0 L
    # 0.02-0.10 109/L" — L/H is a low/high flag, not a litre unit.
    flag = re.match(r"\s*[LH]\b(?=\s*(?:[-+0-9<>≤≥\(]|10(?:\^|9|12)))",
                    tail_clean)
    if flag and _norm_unit(PARAMS[pid]["unit"]) not in ("l", "ml"):
        tail = tail[flag.end():]
        tail_clean = tail_clean[flag.end():]
    ref_low, ref_high, range_end = _printed_range_from(tail)
    if ref_low is None and ref_high is None:
        # Bracketed range before the value: "Haemoglobin (13-17) 10.2".
        for bracket in re.finditer(r"\(([^)]*)\)|\[([^\]]*)\]",
                                   rest[:m.start()]):
            ref_low, ref_high, _end = _printed_range_from(
                bracket.group(1) or bracket.group(2) or "")
            if ref_low is not None or ref_high is not None:
                break
    unit = _known_unit_at(tail_clean)
    if not unit and range_end:
        unit = _known_unit_at(tail[range_end:range_end + 40])
    if not unit:
        # Column layout: "169   150 - 410   109/L" — the unit sits
        # after the printed range, not right after the value.
        si = re.search(r"\b(10\^\d{1,2}/[A-Za-zµμ]+|10(?:9|12)/L)\b", tail)
        if si:
            unit = _norm_unit(si.group(1))
    if not unit:
        unit_m = _UNIT_RE.match(tail_clean)
        unit = _norm_unit(unit_m.group(1)) if unit_m else ""
    convert = _converter(pid, unit, value)
    if convert is None:
        return None  # real unit, no known conversion: skip, don't guess
    details = {"value": round(convert(value), 6), "unit": unit,
               "raw_value": value}
    if ref_low is not None or ref_high is not None:
        lo = round(convert(ref_low), 6) if ref_low is not None else None
        hi = round(convert(ref_high), 6) if ref_high is not None else None
        if lo is None or hi is None or lo < hi:
            details["ref_low"], details["ref_high"] = lo, hi
    return details


def _read_value(pid, rest):
    details = _read_value_details(pid, rest)
    return details["value"] if details else None


_BARE_NUM = re.compile(r"^[-+]?\d[\d,]*(?:\.\d+)?$")
_INTERVAL_LINE = re.compile(
    r"^[-+]?\d[\d,]*(?:\.\d+)?\s*(?:-|–|—|\x96|\x97)\s*"
    r"[-+]?\d[\d,]*(?:\.\d+)?$")
_RANGE_LINE = re.compile(
    r"^[-+]?\d[\d,]*(?:\.\d+)?\s*(?:-|–|—|\x96|\x97|to)\s*"
    r"[-+]?\d[\d,]*(?:\.\d+)?$", re.I)
_ONE_SIDED_LINE = re.compile(
    r"^(?:<=|>=|<|>|≤|≥)\s*=?\s*[-+]?\d[\d,]*(?:\.\d+)?$")
_QUALIFIERS = {"fbs": r"fasting", "ppbs": r"post[\s-]*prandial"}


def _line_starts_param(line):
    return any((m := pat.search(line)) and m.start() <= 2
               for _pid, pat in _PATTERNS)


def _lookahead_details(pid, lines, i):
    """Column-layout PDFs (pure-Python extraction, no pdftotext) put
    name / value / range / unit on separate lines:
        Haemoglobin | 13.8 | 13-17 | g/dL
        Platelet Count (PLT) | 169 | 150 - 410 | 10 | 9 | /L
        Glucose (F) | Fasting | 78.8 | 60 - 100 | mg/dl
        SGPT | 22.7 | < | 50 | U/L
    Collect the value line, printed-range lines (including labelled
    desirable/sufficiency bands) and the unit line, skipping flags
    and non-normal bands. Returns (details, last_line_index_used)."""
    if i + 1 >= len(lines):
        return None, i
    value_i = i + 1
    qualifier = _QUALIFIERS.get(pid)
    if qualifier:
        qm = re.match(rf"{qualifier}\b\s*[:\-]?\s*(.*)$",
                       lines[value_i], re.I)
        if qm:
            if qm.group(1).strip():
                details = _read_value_details(pid, " " + qm.group(1))
                return details, (value_i if details else i)
            value_i += 1
            if value_i >= len(lines):
                return None, i
    first = lines[value_i]
    if not _BARE_NUM.match(first) and not (
            pid in _INTERVAL_PIDS and _INTERVAL_LINE.match(first)):
        return None, i
    range_parts, unit, last = [], "", value_i
    skip_band_value = False
    j = value_i + 1
    while j < min(value_i + 14, len(lines)):
        ln = lines[j]
        if ln.startswith("**END OF REPORT**") \
                or ln.startswith("Patient Name"):
            break
        if skip_band_value:
            # Value line of a split non-normal band, e.g.
            # "Deficiency <" then "20 ng/ml" — never the range/unit.
            skip_band_value = False
            j += 1
            continue
        if _RANGE_LINE.match(ln):
            range_parts.append(ln)
            last = j
            j += 1
            continue
        if _ONE_SIDED_LINE.match(ln):
            range_parts.append(ln)
            last = j
            j += 1
            continue
        if ln in ("<", ">", "<=", ">=", "≤", "≥") \
                and j + 1 < len(lines) and _BARE_NUM.match(lines[j + 1]):
            range_parts.append(ln + " " + lines[j + 1])
            last = j + 1
            j += 2
            continue
        if _LABELLED_RANGE.search(ln):
            range_parts.append(ln)
            last = j
            j += 1
            continue
        if re.match(r"(deficiency|insufficiency|toxicity|borderline|"
                    r"high|low)\b", ln, re.I):
            # Non-normal band: skip it (and its split value line) so
            # a following sufficiency band / unit can still be found.
            skip_band_value = bool(re.search(r"[<>≤≥]\s*$", ln))
            j += 1
            continue
        if range_parts and re.match(r"^=\s*[-+]?\d", ln):
            range_parts.append(ln)  # "Desirable: <" then "= 200"
            last = j
            j += 1
            continue
        if ln in ("L", "H"):
            last = j
            j += 1
            continue
        if ln == "10" and j + 2 < len(lines) \
                and re.fullmatch(r"\d{1,2}", lines[j + 1]) \
                and lines[j + 2].startswith("/"):
            unit, last = f"10^{lines[j + 1]}{lines[j + 2]}", j + 2
            break
        unit_m = _UNIT_RE.match(ln)
        if unit_m and _norm_unit(unit_m.group(1)) in _KNOWN_UNITS \
                and not _line_starts_param(ln):
            unit, last = unit_m.group(1), j
            break
        if _line_starts_param(ln):
            break
        if range_parts and j <= value_i + 11:
            j += 1  # method lines between range and unit
            continue
        break
    details = _read_value_details(
        pid, f" {first} {' '.join(range_parts)} {unit}")
    return details, (last if details else i)


def _lookahead_value(pid, lines, i):
    details, last = _lookahead_details(pid, lines, i)
    return (details["value"] if details else None), last


def parse_report_details(text):
    """Extract {param_id: value}, source lines and printed reference
    ranges from pasted/OCR'd report text. Ranges are converted into
    the KB unit with the same converter as the value and take
    priority over KB ranges in analyze(). User must confirm values
    before trusting (OCR can err)."""
    found, sources, ranges, used_lines = {}, {}, {}, set()
    text = _clean_pdf_escapes(text)
    # Some extractors mangle en/em dashes in range bands.
    text = text.replace("\x96", "–").replace("\x97", "—")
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
            details = _read_value_details(pid, ln[m.end():])
            last = i
            used_lines.add(i)  # this line belongs to this param either way
            if details is None:
                details, last = _lookahead_details(pid, lines, i)
                if details is not None:
                    used_lines.update(range(i, last + 1))
            if details is None:
                continue  # rejected (range/bracket/unit): keep looking
            found[pid] = details["value"]
            sources[pid] = " ".join(lines[i:last + 1])
            if "ref_low" in details:
                ranges[pid] = {"ref_low": details["ref_low"],
                               "ref_high": details["ref_high"]}
            else:
                # Labelled normal band on a following line, e.g.
                # Vitamin D value line, then "Sufficiency 30-100".
                for j in range(last + 1, min(last + 5, len(lines))):
                    if j in used_lines or not _LABELLED_RANGE.search(lines[j]):
                        continue
                    lo, hi, _end = _printed_range_from(lines[j])
                    if lo is None and hi is None:
                        continue
                    convert = _converter(pid, details.get("unit", ""),
                                         details.get("raw_value",
                                                     details["value"]))
                    if convert is None:
                        break
                    ranges[pid] = {
                        "ref_low": round(convert(lo), 6) if lo is not None else None,
                        "ref_high": round(convert(hi), 6) if hi is not None else None}
                    sources[pid] += " | " + lines[j]
                    used_lines.add(j)
                    break
            break
    # BP written as 128/84; bracketed readings are reference text, skip them
    plain = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", text)
    m = re.search(r"(?<!\d)(\d{2,3})\s*/\s*(\d{2,3})(?!\d)", plain)
    if m and ("bp" in plain.lower() or "blood pressure" in plain.lower()):
        line = next((ln for ln in lines if m.group(0) in ln), m.group(0))
        if "bp_sys" not in found: found["bp_sys"] = float(m.group(1)); sources["bp_sys"] = line
        if "bp_dia" not in found: found["bp_dia"] = float(m.group(2)); sources["bp_dia"] = line
    return {"values": found, "sources": sources, "ranges": ranges}

def parse_report_text(text):
    return parse_report_details(text)["values"]
