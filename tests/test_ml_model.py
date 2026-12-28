import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from ml_model import classify_line
def test_labels():
    assert classify_line("Hemoglobin 13.5 g/dL")["label"] == "lab_result"
    assert classify_line("Tab Paracetamol 500mg BD after food")["label"] == "medicine"
    assert classify_line("Patient Name: X Age 30")["label"] == "other"
if __name__ == "__main__":
    test_labels(); print("ml ok")
