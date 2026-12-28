"""Trained ML line classifier for extraction routing ONLY.

Multinomial Naive Bayes (word + char n-grams), trained by ml/train.py on a
lab-report-corpus v1.0.0 (4,000 synthetic reports, CC BY 4.0) for
lab_result/other lines plus KB-synthetic medicine lines; see ml/train.py. It labels each line lab_result / medicine / other so
extraction can route lines; it NEVER diagnoses, never interprets values,
and never recommends medicines or doses. Rule engine + user confirmation
remain authoritative.
"""
import json, math, os, re
from collections import Counter

_MODEL = None
_PATH = os.path.join(os.path.dirname(__file__), "ml_model.json")

def features(text):
    t = re.sub(r"\d+(?:[.,]\d+)?", " NUM ", text.lower())
    words = re.findall(r"[a-z][a-z\-/]*|num", t)
    feats = ["w:"+w for w in words] + ["w:"+a+"_"+b for a,b in zip(words, words[1:])]
    s = " " + re.sub(r"[^a-z ]", " ", t) + " "
    feats += ["c:"+s[i:i+4] for i in range(len(s)-3)]
    if re.search(r"\d", text): feats.append("has_digit")
    if re.search(r"\b(mg|ml|mcg|tab|cap|syp|od|bd|tds|hs|sos)\b", t): feats.append("rx_token")
    if re.search(r"(mg/dl|g/dl|mmol|iu/l|/ul|%|mmhg|ng/ml|pg/ml)", t): feats.append("lab_unit")
    return feats

def _load():
    global _MODEL
    if _MODEL is None:
        try:
            with open(_PATH) as f: _MODEL = json.load(f)
        except Exception:
            _MODEL = {}
    return _MODEL

def classify_line(text):
    m = _load()
    if not m: return {"label": "other", "confidence": 0.0, "model": "unavailable"}
    counts = Counter(features(text)); scores = {}
    for label, lp in m["log_prior"].items():
        s = lp; fl = m["log_prob"].get(label, {})
        for f, c in counts.items(): s += c * fl.get(f, m["unk_log_prob"][label])
        scores[label] = s
    best = max(scores, key=scores.get)
    mx = max(scores.values()); ex = {k: math.exp(v-mx) for k, v in scores.items()}
    return {"label": best, "confidence": round(ex[best]/sum(ex.values()), 4),
            "model": m.get("name", "nb-line-classifier")}

def classify_lines(text):
    return [{"line": ln.strip(), **classify_line(ln)}
            for ln in (text or "").splitlines() if ln.strip()][:200]
