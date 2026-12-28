"""Generate dataset from KB, train Naive Bayes, evaluate held-out, save model.
Synthetic data only — no patient data. Extraction routing, NOT diagnosis."""
import csv, json, math, os, random, sys
from collections import Counter, defaultdict
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from kb import PARAMS
from prescription import MEDS
from ml_model import features

random.seed(42)
UNITS = ["mg/dL","g/dL","mmol/L","IU/L","/uL","%","ng/mL","pg/mL","mmHg","cells/uL"]
def noise(s):
    r = random.random()
    if r < .15: s = s.replace("0","O").replace("1","l")
    if r < .1: s = s.upper()
    return s
rows = []
for p in PARAMS.values():
    for a in p["aliases"][:2]:
        for tpl in ["{a} {v} {u}", "{a}: {v} {u} ({lo}-{hi})", "{a}   {v}   {u}   H",
                    "Test {a} Result {v} {u}", "{a} {v}"]:
            rows.append((noise(tpl.format(a=a.title(), v=round(random.uniform(1,200),1),
                        u=p.get("unit") or random.choice(UNITS), lo=1, hi=10)), "lab_result"))
for med in MEDS:
    for a in med[1][:2]:
        for tpl in ["Tab {a} {d}mg OD x 5 days", "Cap {a} {d}mg BD after food",
                    "Rx {a} {d}mg 1-0-1", "Syp {a} 5ml TDS", "{a} {d} mg HS"]:
            rows.append((noise(tpl.format(a=a.title(), d=random.choice([5,10,20,50,100,250,500]))), "medicine"))
for tpl in ["Patient Name: X Age 30 Sex M", "Dr. Sharma MBBS Reg No 12345",
            "Report Date 12/01/2026 Lab No 778", "Please bring previous reports",
            "Address: MG Road Phone 9999999999", "Sample collected at home",
            "Signature of pathologist", "Page 1 of 2", "Fasting required 10 hours",
            "Clinic timing 9am to 9pm", "Next visit after 2 weeks", "Thank you"]:
    for i in range(60): rows.append((noise(tpl), "other"))
random.shuffle(rows)
split = int(len(rows)*.8); train, test = rows[:split], rows[split:]
labels = sorted({y for _,y in rows})
fc = {l: Counter() for l in labels}; dc = Counter()
for x,y in train:
    dc[y]+=1; fc[y].update(features(x))
vocab = set().union(*[set(c) for c in fc.values()]); V=len(vocab)
model = {"name":"multinomial-nb word+char4gram v1", "labels":labels,
  "log_prior":{l: math.log(dc[l]/len(train)) for l in labels},
  "log_prob":{l:{f: math.log((fc[l][f]+1)/(sum(fc[l].values())+V)) for f in vocab} for l in labels},
  "unk_log_prob":{l: math.log(1/(sum(fc[l].values())+V)) for l in labels}}
here=os.path.dirname(__file__)
with open(os.path.join(here,"dataset.csv"),"w",newline="") as f:
    w=csv.writer(f); w.writerow(["text","label","split"])
    w.writerows([(x,y,"train") for x,y in train]+[(x,y,"test") for x,y in test])
with open(os.path.join(here,"..","backend","ml_model.json"),"w") as f: json.dump(model,f)
# evaluate with saved model via ml_model
import ml_model; ml_model._MODEL=None
conf=defaultdict(Counter); correct=0
for x,y in test:
    p=ml_model.classify_line(x)["label"]; conf[y][p]+=1; correct+= p==y
metrics={"dataset_rows":len(rows),"train":len(train),"test":len(test),
  "accuracy":round(correct/len(test),4),
  "per_label":{l:{"precision":round(conf[l][l]/max(1,sum(conf[o][l] for o in labels)),4),
                  "recall":round(conf[l][l]/max(1,sum(conf[l].values())),4)} for l in labels},
  "note":"Synthetic KB-generated data; extraction routing only, not diagnosis. Real-world accuracy needs consented real reports."}
with open(os.path.join(here,"metrics.json"),"w") as f: json.dump(metrics,f,indent=2)
print(json.dumps(metrics,indent=2))
