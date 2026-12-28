"""Trained ML line classifier for extraction routing ONLY (v4 ensemble).

Ensemble of Complement Naive Bayes + Multinomial Naive Bayes + averaged
perceptron over word/char/shape features, trained by ml/train.py on
lab-report-corpus v1.0.0 (4,000 synthetic reports, CC BY 4.0, report-level
split), RxHandBD prescription word labels (CC BY 4.0, grouped-by-word
validation, official test), KB-synthetic Indian lab/medicine lines and
OCR-noise augmentation in TRAIN ONLY. Ensemble weights, temperature
calibration and the abstention threshold are selected on validation;
the held-out test split is evaluated once (see ml/metrics.json).

It labels each line lab_result / medicine / other so extraction can route
lines, and flags low-confidence lines needs_review instead of pretending
certainty. It NEVER diagnoses, never interprets values, and never
recommends medicines or doses. Rule engine + user confirmation remain
authoritative.
"""
import json, math, os, re, unicodedata
from collections import Counter

_MODEL = None
_PATH = os.path.join(os.path.dirname(__file__), "ml_model.json")

_LAB_UNITS = ("mg/dl|g/dl|gm/dl|mmol/l|umol/l|iu/l|u/l|/ul|/µl|/cumm|"
              "cells/cumm|million|lakhs?|ng/ml|pg/ml|ug/dl|µg/dl|mg/l|g/l|"
              "mmhg|mm/hr|fl|pg|meq/l|iu/ml|miu/l|ng/dl|%")
_RX = r"(tab|cap|syp|inj|oint|drops?|mg|mcg|ml|od|bd|tds|qid|hs|sos|stat|"
_RX += r"1-0-1|1-1-1|0-0-1|after food|before food|twice|thrice|daily)"


def _fold(text):
    """Lowercase + strip accents so unseen locales/OCR variants share feats."""
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c))
    return t.lower()


def features(text):
    raw = (text or "")[:400]
    t = _fold(raw)
    # OCR confusables inside alphabetic tokens: haem0globin -> haemoglobin
    t = re.sub(r"(?<=[a-z])0(?=[a-z])", "o", t)
    t = re.sub(r"(?<=[a-z])1(?=[a-z])", "l", t)
    t = re.sub(r"(?<=[a-z])5(?=[a-z])", "s", t)
    nums = re.findall(r"\d+(?:[.,]\d+)?", t)
    tnum = re.sub(r"\d+(?:[.,]\d+)?", " NUM ", t)
    words = re.findall(r"[a-z][a-z\-/]*|num", tnum)
    feats = ["w:" + w for w in words]
    feats += ["w:" + a + "_" + b for a, b in zip(words, words[1:])]
    s = " " + re.sub(r"[^a-z ]", " ", tnum) + " "
    for n in (3, 4, 5):
        feats += [f"c{n}:" + s[i:i + n] for i in range(len(s) - n + 1)]
    # --- structural / shape features (layout-invariant) ---
    if nums:
        feats.append("has_digit")
        feats.append("nnum:" + str(min(len(nums), 5)))
    if re.search(r"\d+[.,]\d+", t):
        feats.append("has_decimal")
    if re.search(r"\d\s*[-–]\s*\d", t):
        feats.append("has_range")
    if re.search(r"[<>≤≥]\s*\d", t):
        feats.append("has_inequality")
    if re.search(r"[*#↑↓]\s*$|\*\s", raw):
        feats.append("has_flag")
    if re.search(_LAB_UNITS, t):
        feats.append("lab_unit")
    if re.search(r"\b" + _RX + r"\b", t):
        feats.append("rx_token")
    if re.search(r"\b(patient|name|age|sex|gender|date|address|phone|"
                 r"collected|reported|sample|lab|hospital|doctor|ref|"
                 r"page|report|result|reference|units?|test|investigation|"
                 r"signature|verified|method|specimen)\b", t):
        feats.append("header_word")
    if ":" in raw:
        feats.append("has_colon")
    if re.search(r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}", t):
        feats.append("has_date")
    if re.search(r"\b\d{10}\b", t):
        feats.append("has_phone")
    alpha = [c for c in raw if c.isalpha()]
    if alpha and sum(c.isupper() for c in alpha) / len(alpha) > 0.8:
        feats.append("all_caps")
    feats.append("len:" + str(min(len(words) // 3, 8)))
    if words and words[0] in ("tab", "cap", "syp", "inj"):
        feats.append("starts_rx_form")
    return feats


def _load():
    global _MODEL
    if _MODEL is None:
        try:
            with open(_PATH) as f:
                _MODEL = json.load(f)
        except Exception:
            _MODEL = {}
    return _MODEL


def _softmax(scores, temperature=1.0):
    mx = max(scores.values())
    ex = {k: math.exp((v - mx) / max(temperature, 1e-6))
          for k, v in scores.items()}
    tot = sum(ex.values()) or 1.0
    return {k: v / tot for k, v in ex.items()}


def classify_line(text):
    m = _load()
    if not m:
        return {"label": "other", "confidence": 0.0,
                "model": "unavailable", "needs_review": True}
    counts = Counter(features(text))
    labels = m["labels"]
    # Each sub-model contributes log-probabilities; ensemble weights were
    # selected on the validation split (ml/train.py).
    total = {l: 0.0 for l in labels}
    for sub in m["models"]:
        w = sub.get("weight", 1.0)
        if sub["type"] in ("mnb", "cnb"):
            scores = {}
            for l in labels:
                fl, u = sub["log_prob"].get(l, {}), sub["unk_log_prob"][l]
                scores[l] = sub["log_prior"][l] + sum(
                    c * fl.get(f, u) for f, c in counts.items())
            # ComplementNB scores are negative evidence: lower is better,
            # stored pre-negated in the model file so higher is better here.
            probs = _softmax(scores, sub.get("temperature", 1.0))
        else:  # averaged perceptron: linear scores -> softmax
            scores = {l: sub["bias"].get(l, 0.0) for l in labels}
            scale = 1.0 / math.sqrt(sum(counts.values())) if sub.get("normalize") else 1.0
            for f, c in counts.items():
                c = c * scale
                wf = sub["weights"].get(f)
                if wf:
                    for l, v in wf.items():
                        scores[l] += c * v
            probs = _softmax(scores, sub.get("temperature", 1.0))
        for l in labels:
            total[l] += w * math.log(max(probs[l], 1e-12))
    probs = _softmax(total, m.get("temperature", 1.0))
    best = max(probs, key=probs.get)
    conf = probs[best]
    return {"label": best, "confidence": round(conf, 4),
            "probabilities": {l: round(probs[l], 4) for l in labels},
            "needs_review": conf < m.get("abstain_threshold", 0.6),
            "model": m.get("name", "ensemble-line-classifier")}


def classify_lines(text):
    return [{"line": ln.strip(), **classify_line(ln)}
            for ln in (text or "").splitlines() if ln.strip()][:200]
