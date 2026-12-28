"""Train v4 ensemble line classifier with anti-overfit protocol.

Models: Complement Naive Bayes + Multinomial Naive Bayes + averaged
perceptron, over word 1-2gram / char 3-5gram / structural shape features
(backend/ml_model.features). Pure-Python inference, no new dependencies.

Data (ml/dataset.csv.gz, columns text/label/split/source):
- lab_result / other: lab-report-corpus v1.0.0 (LifeFrom & Julian
  Caraulani, CC BY 4.0) 4,000 synthetic lab reports, split BY REPORT
  (train 3,249 / validation 366 / test 385 reports).
- medicine: RxHandBD (Mendeley Data v3, doi:10.17632/dsb5r6vskg.3,
  CC BY 4.0) real handwritten-prescription word labels; official train
  re-split GROUPED BY NORMALIZED WORD into train/validation (validation
  medicine words unseen in training); official test untouched.
- TRAIN ONLY additions (never validation/test): KB-synthetic Indian lab
  lines (all 321 parameters x aliases x layouts), KB-synthetic medicine
  lines (515 medicines / 1,538 aliases), hard-negative header/address/
  instruction lines, and deterministic OCR-noise augmentation of sampled
  training lines. No patient data.

Anti-overfit protocol:
- Sub-model temperatures, ensemble weights, final calibration temperature
  and the abstention (needs_review) threshold are selected on VALIDATION
  only. Test is evaluated once, after retraining on train+validation.
- Duplicate training lines are weight-capped; features are min_df pruned;
  perceptron is class-balanced, averaged over epochs, and weight-pruned.
- Stress evaluation (reported, not tuned on): OCR-corrupted test lines
  and unit/range-stripped test lines.

Routing ONLY: never diagnosis, value interpretation, or dose advice.
"""
import csv, gzip, json, math, os, random, re, sys
from collections import Counter, defaultdict
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from ml_model import features
import kb, prescription

HERE = os.path.dirname(__file__)
LABELS = ["lab_result", "medicine", "other"]
rng = random.Random(20261228)

rows = []
with gzip.open(os.path.join(HERE, "dataset.csv.gz"), "rt", newline="") as f:
    for r in csv.DictReader(f):
        rows.append((r["text"], r["label"], r["split"], r.get("source", "")))
train0 = [(x, y) for x, y, s, _ in rows if s == "train"]
val = [(x, y) for x, y, s, _ in rows if s == "validation"]
test = [(x, y) for x, y, s, _ in rows if s == "test"]

# ---------------------------------------------------------------- synthetic
def synthetic():
    out = []
    layouts = ["{n}  {v}  {u}  {lo}-{hi}", "{n} : {v} {u} ({lo} - {hi})",
               "{n}   {v} *  {u}   [{lo} - {hi}]", "{n}  {v} {u}",
               "{n} - {v} {u}  Ref: {lo} to {hi}", "{n} {v}",
               "{n} : {v} {u}  H", "{n}   {v}   {u}   <= {hi}"]
    for p in kb.PARAMS.values():
        names = list(dict.fromkeys([p["name"]] + [a.title() for a in p["aliases"]
                                                  if len(a) > 2]))
        for i, n in enumerate(names[:4]):
            for j in range(4):
                lo = p["low"] if p["low"] is not None else 1.0
                hi = p["high"] if p["high"] is not None else lo * 2
                v = round(rng.uniform(lo * 0.6, hi * 1.4), 2)
                out.append((layouts[(i + j) % len(layouts)].format(
                    n=n, v=v, u=p["unit"], lo=lo, hi=hi), "lab_result"))
    forms = ["Tab", "Cap", "Syp", "Inj", ""]
    freq = ["OD", "BD", "TDS", "HS", "SOS", "1-0-1", "1-1-1", "after food",
            "before food", "twice daily", ""]
    for m in prescription.MEDS:
        for a in m[1][:3]:
            for j in range(2):
                dose = rng.choice(["250mg", "500mg", "10mg", "5ml", "650mg", ""])
                out.append((f"{rng.choice(forms)} {a.title()} {dose} "
                            f"{rng.choice(freq)}".strip(), "medicine"))
            out.append((a.title(), "medicine"))
    hard_other = [
        "Patient Name: {n}  Age: {a} Years  Sex: {s}", "Collected: {d}  Reported: {d}",
        "Page {a} of 2", "Reference Interval  Units  Flag", "Test  Result  Units",
        "Dr. {n}  MBBS MD", "{n} Diagnostics & Research Centre",
        "Sample ID: {a}{a}{a}  Barcode", "Method: Spectrophotometry",
        "Please correlate clinically", "Drink plenty of water and take rest",
        "Review after 7 days", "Next visit: {d}", "Phone: 98{a}{a}{a}{a}{a}{a}{a}{a}",
        "Address: MG Road, Patna 800001", "This is a computer generated report",
        "Electronically verified by {n}", "Specimen: Serum", "Fasting: 10 hours",
        "Take medicine as advised by your doctor", "Avoid oily food",
        "Investigation  Observed Value  Biological Reference Interval",
        "Name of Test  Result  Unit  Normal Range", "End of Report",
        "For queries call {a}{a}{a}{a}{a}{a}{a}{a}{a}{a}", "Lab No: {a}{a}{a}{a}",
    ]
    names = ["A Sharma", "R Kumar", "S Verma", "P Singh", "K Gupta"]
    for t in hard_other:
        for _ in range(120):
            out.append((t.format(n=rng.choice(names), a=rng.randint(1, 9),
                                 s=rng.choice(["Male", "Female"]),
                                 d=f"{rng.randint(1,28):02d}/12/2026"), "other"))
    for _ in range(1200):
        toks = ["".join(rng.choice("bcdfghjklmnpqrstvwxz")
                        for _ in range(rng.randint(3, 7)))
                for _ in range(rng.randint(2, 3))]
        out.append((" ".join(toks), "other"))
    return out

# ------------------------------------------------------------- OCR augmentation
_CONFUSE = [("o", "0"), ("l", "1"), ("s", "5"), ("e", "3"), ("a", "@"),
            ("rn", "m"), ("cl", "d"), ("i", "1"), ("g", "9"), ("b", "8")]

def ocr_corrupt(text, rate=0.08):
    out = []
    for ch in text:
        r = rng.random()
        if r < rate * 0.4:
            continue  # dropped character
        if r < rate:
            for a, b in _CONFUSE:
                if ch.lower() == a:
                    ch = b
                    break
        out.append(ch)
    t = "".join(out)
    if rng.random() < 0.3:
        t = t.replace("  ", " ").replace(":", " ")
    if rng.random() < 0.2:
        t = t.upper()
    return t

def augmented(base):
    by = defaultdict(list)
    for x, y in sorted(set(base)):
        by[y].append(x)
    out = []
    caps = {"medicine": 9000, "lab_result": 15000, "other": 15000}
    for y, xs in by.items():
        rng.shuffle(xs)
        for x in xs[:caps[y]]:
            out.append((ocr_corrupt(x), y))
    return out

# ------------------------------------------------------------------- features
_cache = {}
def feats(x):
    if x not in _cache:
        _cache[x] = Counter(features(x))
    return _cache[x]

def build_vocab(train, min_df=3):
    df = Counter()
    for x, _ in set(train):
        for f in feats(x):
            df[f] += 1
    return {f for f, d in df.items() if d >= min_df}

# ------------------------------------------------------------------------ NB
def build_nb(train, vocab, alpha=0.3, dup_cap=20, complement=False):
    uniq = Counter(train)
    fc = {l: Counter() for l in LABELS}
    dc = Counter()
    for (x, y), n in uniq.items():
        w = min(n, dup_cap)
        dc[y] += w
        for f, c in feats(x).items():
            if f in vocab:
                fc[y][f] += w * c
    V = len(vocab)
    log_prob, unk = {}, {}
    if complement:
        all_fc = Counter()
        for l in LABELS:
            all_fc.update(fc[l])
        for l in LABELS:
            comp = {f: all_fc[f] - fc[l][f] for f in vocab}
            denom = sum(comp.values()) + alpha * V
            # stored negated: higher score = better (see ml_model.py)
            unk[l] = round(-math.log(alpha / denom), 4)
            log_prob[l] = {f: v for f in vocab
                           if abs((v := round(-math.log((comp[f] + alpha) / denom), 4)) - unk[l]) >= 0.08}
        log_prior = {l: 0.0 for l in LABELS}
    else:
        total = sum(dc.values())
        log_prior = {l: math.log(dc[l] / total) for l in LABELS}
        for l in LABELS:
            denom = sum(fc[l].values()) + alpha * V
            unk[l] = round(math.log(alpha / denom), 4)
            log_prob[l] = {f: v for f in vocab
                           if abs((v := round(math.log((fc[l][f] + alpha) / denom), 4)) - unk[l]) >= 0.08}
    return {"type": "cnb" if complement else "mnb", "log_prior": log_prior,
            "log_prob": log_prob, "unk_log_prob": unk}

def nb_scores(model, x):
    counts = feats(x)
    return {l: model["log_prior"][l] + sum(
        c * model["log_prob"][l].get(f, model["unk_log_prob"][l])
        for f, c in counts.items()) for l in LABELS}

# ----------------------------------------------------------------- perceptron
def build_perceptron(train, vocab, epochs=7, cap_per_class=26000):
    by = defaultdict(list)
    for x, y in set(train):
        by[y].append(x)
    data = []
    for y, xs in by.items():
        rng.shuffle(xs)
        data += [(x, y) for x in xs[:cap_per_class]]
    index = {f: i for i, f in enumerate(sorted(vocab))}
    W = [[0.0, 0.0, 0.0] for _ in index]
    bias = [0.0, 0.0, 0.0]
    avg_W = [[0.0, 0.0, 0.0] for _ in index]
    avg_bias = [0.0, 0.0, 0.0]
    encoded = []
    for x, y in data:
        raw = [(index[f], c) for f, c in feats(x).items() if f in index]
        scale = 1.0 / math.sqrt(sum(c for _, c in raw) or 1)
        ids = [(i, c * scale) for i, c in raw]
        encoded.append((ids, LABELS.index(y)))
    for ep in range(epochs):
        rng.shuffle(encoded)
        for ids, yi in encoded:
            scores = bias[:]
            for i, c in ids:
                w = W[i]
                scores[0] += c * w[0]; scores[1] += c * w[1]; scores[2] += c * w[2]
            pred = max(range(3), key=lambda k: scores[k])
            if pred != yi or scores[yi] - scores[pred] < 1.0:
                for i, c in ids:
                    W[i][yi] += c
                    W[i][pred] -= c
                bias[yi] += 1; bias[pred] -= 1
        for i in range(len(W)):
            a, w = avg_W[i], W[i]
            a[0] += w[0]; a[1] += w[1]; a[2] += w[2]
        for k in range(3):
            avg_bias[k] += bias[k]
    weights = {}
    for f, i in index.items():
        w = [round(v / epochs, 4) for v in avg_W[i]]
        if max(abs(v) for v in w) >= 0.05:
            weights[f] = {LABELS[k]: w[k] for k in range(3) if w[k]}
    return {"type": "perceptron", "normalize": True, "weights": weights,
            "bias": {LABELS[k]: round(avg_bias[k] / epochs, 4) for k in range(3)}}

def perc_scores(model, x):
    scores = {l: model["bias"].get(l, 0.0) for l in LABELS}
    counts = feats(x)
    scale = 1.0 / math.sqrt(sum(counts.values()) or 1)
    for f, c0 in counts.items():
        c = c0 * scale
        wf = model["weights"].get(f)
        if wf:
            for l, v in wf.items():
                scores[l] += c * v
    return scores

# ------------------------------------------------------------------ ensemble
def softmax(scores, temp=1.0):
    mx = max(scores.values())
    ex = {k: math.exp((v - mx) / max(temp, 1e-6)) for k, v in scores.items()}
    tot = sum(ex.values()) or 1.0
    return {k: v / tot for k, v in ex.items()}

def sub_scores(models, x):
    return [nb_scores(models[0], x), nb_scores(models[1], x),
            perc_scores(models[2], x)]

def ensemble_probs(all_scores, temps, weights, final_temp=1.0):
    total = {l: 0.0 for l in LABELS}
    for scores, t, w in zip(all_scores, temps, weights):
        if w == 0:
            continue
        p = softmax(scores, t)
        for l in LABELS:
            total[l] += w * math.log(max(p[l], 1e-12))
    return softmax(total, final_temp)

def evaluate_probs(prob_list, data):
    conf = defaultdict(Counter)
    correct = 0
    for p, (_, y) in zip(prob_list, data):
        pred = max(p, key=p.get)
        conf[y][pred] += 1
        correct += pred == y
    per, f1s = {}, []
    for l in LABELS:
        prec = conf[l][l] / max(1, sum(conf[o][l] for o in LABELS))
        rec = conf[l][l] / max(1, sum(conf[l].values()))
        f1 = 2 * prec * rec / max(1e-9, prec + rec)
        f1s.append(f1)
        per[l] = {"precision": round(prec, 4), "recall": round(rec, 4),
                  "f1": round(f1, 4), "support": sum(conf[l].values())}
    return {"rows": len(data), "accuracy": round(correct / len(data), 4),
            "macro_f1": round(sum(f1s) / len(f1s), 4), "per_label": per,
            "confusion": {l: dict(conf[l]) for l in LABELS}}

def nll(prob_list, data):
    return -sum(math.log(max(p[y], 1e-12))
                for p, (_, y) in zip(prob_list, data)) / len(data)

def train_models(base, alphas=(0.3, 0.3)):
    synth = synthetic()
    aug = augmented(base)
    train = base + synth + aug
    vocab = build_vocab(train)
    models = [build_nb(train, vocab, alpha=alphas[0], complement=True),
              build_nb(train, vocab, alpha=alphas[1], complement=False),
              build_perceptron(train, vocab)]
    return models, {"synthetic": len(synth), "augmented": len(aug),
                    "vocab": len(vocab)}, train, vocab

# --- phase 1: train on train only, select everything on validation ---
models, info, _train_full, _vocab = train_models(train0)
# NB alpha selected on validation (perceptron fixed during this step)
alphas = []
for idx, comp in ((0, True), (1, False)):
    best = None
    for a in (0.05, 0.1, 0.3, 0.5, 1.0, 2.0):
        cand = build_nb(_train_full, _vocab, alpha=a, complement=comp)
        probs = [softmax(nb_scores(cand, x), 8) for x, _ in val]
        ev = evaluate_probs(probs, val)
        key = (ev["macro_f1"], -nll(probs, val))
        if best is None or key > best[0]:
            best = (key, a, cand)
    alphas.append(best[1]); models[idx] = best[2]
val_scores = [sub_scores(models, x) for x, _ in val]
temps = []
for i in range(3):
    best = min((nll([softmax(s[i], t) for s in val_scores], val), t)
               for t in (0.2, 0.5, 1, 2, 4, 8, 16, 32, 64, 128, 256, 512))
    temps.append(best[1])
weight_grid = [(a/10, b/10, (10-a-b)/10) for a in range(11)
               for b in range(11 - a)]
scored = []
for w in weight_grid:
    probs = [ensemble_probs(s, temps, w) for s in val_scores]
    ev = evaluate_probs(probs, val)
    scored.append((ev["macro_f1"], -nll(probs, val), w))
scored.sort(reverse=True)
weights = list(scored[0][2])
val_probs_raw = [ensemble_probs(s, temps, weights) for s in val_scores]
final_temp = min((nll([softmax({l: math.log(max(p[l], 1e-12)) for l in LABELS}, t)
                        for p in val_probs_raw], val), t)
                 for t in (0.5, 0.7, 0.85, 1, 1.2, 1.5, 2))[1]
val_probs = [ensemble_probs(s, temps, weights, final_temp) for s in val_scores]
val_metrics = evaluate_probs(val_probs, val)
# abstention: lowest threshold with >=99.5% precision on accepted val lines
abstain, coverage = 0.9, None
for t in [i / 100 for i in range(50, 100)]:
    acc = [(p, y) for p, (_, y) in zip(val_probs, val) if max(p.values()) >= t]
    if (len(acc) / len(val) >= 0.97 and acc and
            sum(max(p, key=p.get) == y for p, y in acc) / len(acc) >= 0.995):
        abstain, coverage = t, round(len(acc) / len(val), 4)

# --- phase 2: retrain train+validation, evaluate test once + stress ---
final_models, info2, _, _ = train_models(train0 + val, alphas=tuple(alphas))
for m, t, w in zip(final_models, temps, weights):
    m["temperature"], m["weight"] = t, w
model = {"name": "ensemble cnb+mnb+perceptron v4 lab-corpus+rxhandbd+kb-synthetic+ocr-aug",
         "labels": LABELS, "models": final_models,
         "temperature": final_temp, "abstain_threshold": abstain}
with open(os.path.join(HERE, "..", "backend", "ml_model.json"), "w") as f:
    json.dump(model, f)

def predict_probs(data):
    return [ensemble_probs(sub_scores(final_models, x), temps, weights,
                           final_temp) for x, _ in data]

test_probs = predict_probs(test)
stress_ocr = [(ocr_corrupt(x, rate=0.14), y) for x, y in test]
stress_strip = [(re.sub(r"\d+(?:[.,]\d+)?\s*[-–]\s*\d+(?:[.,]\d+)?|"
                        r"(mg/dl|g/dl|mmol/l|iu/l|u/l|/ul|ng/ml|pg/ml|%|fl|pg)",
                        " ", x, flags=re.I), y) for x, y in test]
accepted = [(p, y) for p, (_, y) in zip(test_probs, test)
            if max(p.values()) >= abstain]
metrics = {
    "dataset": "lab-report-corpus v1.0.0 (CC BY 4.0, 4000 reports, report-level "
               "split) + RxHandBD v3 (CC BY 4.0, doi:10.17632/dsb5r6vskg.3, "
               "grouped-by-word validation, official test) + KB-synthetic "
               "Indian lab/medicine + hard negatives + OCR augmentation "
               "(train only)",
    "dataset_rows": len(rows), "train": len(train0), "validation": len(val),
    "test": len(test),
    "split_counts": {f"{s}/{l}": n for (s, l), n in
                     sorted(Counter((s, l) for _, l, s, _ in rows).items())},
    "source_counts": dict(Counter(src for *_, src in rows)),
    "train_only_additions_final": info2,
    "model": "ensemble ComplementNB + MultinomialNB + averaged perceptron, "
             "word1-2gram + char3-5gram + structural shape features, "
             "temperature-calibrated, abstention threshold for needs_review",
    "anti_overfit": "temperatures/ensemble weights/calibration/abstention "
                    "selected on validation only; test evaluated once after "
                    "retraining on train+validation; report-level lab split; "
                    "grouped-by-word RxHandBD validation; synthetic and "
                    "augmented rows train-only; duplicate weight cap; "
                    "min_df=3 pruning; class-balanced averaged perceptron",
    "selected": {"nb_alphas": alphas, "sub_temperatures": temps, "ensemble_weights": weights,
                 "final_temperature": final_temp,
                 "abstain_threshold": abstain,
                 "validation_coverage_at_threshold": coverage},
    "validation_metrics_train_only": val_metrics,
    "test_metrics": evaluate_probs(test_probs, test),
    "test_accepted_precision": {
        "coverage": round(len(accepted) / len(test), 4),
        "accuracy_on_accepted": round(
            sum(max(p, key=p.get) == y for p, y in accepted) / max(1, len(accepted)), 4)},
    "stress_ocr_corrupted_test": evaluate_probs(predict_probs(stress_ocr), stress_ocr),
    "stress_unit_range_stripped_test": evaluate_probs(
        predict_probs(stress_strip), stress_strip),
    "note": "Line classification only (lab_result/medicine/other routing), NOT "
            "value-extraction, OCR, or diagnostic accuracy. Lab corpus is "
            "synthetic; RxHandBD words are real prescription handwriting "
            "labels (text only, no image model). Production launch still "
            "needs validation on consented real Indian reports/prescriptions "
            "and monitoring of needs_review rate."}
with open(os.path.join(HERE, "metrics.json"), "w") as f:
    json.dump(metrics, f, indent=2)
print(json.dumps({k: metrics[k] for k in
                  ("selected", "validation_metrics_train_only", "test_metrics",
                   "test_accepted_precision", "stress_ocr_corrupted_test",
                   "stress_unit_range_stripped_test")}, indent=2))
