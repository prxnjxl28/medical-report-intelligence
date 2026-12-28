import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from ml_model import classify_line

def test_labels():
    assert classify_line("Hemoglobin 13.5 g/dL")["label"] == "lab_result"
    assert classify_line("Tab Paracetamol 500mg BD after food")["label"] == "medicine"
    assert classify_line("Patient Name: X Age 30")["label"] == "other"
    # RxHandBD-style bare prescription word
    assert classify_line("Napa")["label"] == "medicine"
    # OCR-corrupted analyte still routes as lab
    assert classify_line("Haem0globin 9.2 gm/dl")["label"] == "lab_result"
    # gibberish must abstain, not pretend certainty
    r = classify_line("asdf qwer")
    assert r["needs_review"] is True and "probabilities" in r

def test_metrics_protocol():
    p = os.path.join(os.path.dirname(__file__), "..", "ml", "metrics.json")
    m = json.load(open(p))
    assert "RxHandBD" in m["dataset"] and "lab-report-corpus" in m["dataset"]
    assert m["test_metrics"]["macro_f1"] > 0.8
    assert m["selected"]["ensemble_weights"] and "validation" in m["anti_overfit"]

if __name__ == "__main__":
    test_labels(); test_metrics_protocol(); print("ml ok")
