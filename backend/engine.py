"""Rule engine + report-text parser. Educational, not diagnosis."""
import re
from kb import PARAMS, get_range

DISCLAIMER = ("Ye educational explanation hai, diagnosis nahi. "
              "Possible reasons diye hain — confirm doctor se karo. "
              "Report par chhapi reference range ko priority do.")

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
_PATTERNS = [(pid, re.compile(r"(?<![a-z])" + re.escape(a) + r"(?![a-z])", re.I))
             for a, pid in _ALIASES]
_NUM = re.compile(r"[-+]?\d+(?:\.\d+)?")

def parse_report_text(text):
    """Extract {param_id: value} from pasted/OCR'd report text.
    User must confirm values before trusting (OCR can err)."""
    found, used_lines = {}, set()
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
            rest = ln[m.end():]
            nums = _NUM.findall(rest)
            # skip a leading range like "13.0 - 17.0" if value precedes it;
            # first number after name is the value in typical lab layout
            if nums:
                found[pid] = float(nums[0]); used_lines.add(i); break
    # BP written as 128/84
    m = re.search(r"(?<!\d)(\d{2,3})\s*/\s*(\d{2,3})(?!\d)", text)
    if m and ("bp" in text.lower() or "blood pressure" in text.lower()):
        found.setdefault("bp_sys", float(m.group(1)))
        found.setdefault("bp_dia", float(m.group(2)))
    return found
