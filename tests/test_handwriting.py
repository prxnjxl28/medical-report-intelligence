"""Handwritten-prescription OCR recovery tests.

Handwriting OCR garbles medicine names (Paracetarnol, Pantocld).
suggest_medicines must recover the intended name as a confirm-first
suggestion, must not suggest for exact names or ordinary words, and
must never explain/auto-apply anything. Run: python3 test_handwriting.py
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from prescription import suggest_medicines, explain_prescription  # noqa: E402

APP = (ROOT / "frontend/src/App.jsx").read_text()
OCR = (ROOT / "frontend/src/ocr.js").read_text()
API = (ROOT / "frontend/src/api.js").read_text()
LOCALES = json.loads((ROOT / "frontend/src/locales/en.json").read_text())


def _top(text):
    s = suggest_medicines(text)["suggestions"]
    return s[0] if s else None


def test_garbled_names_recovered():
    cases = {
        "Tab Paracetarnol 500 BD after food": "Paracetamol",
        "Cap Amoxycillin 250 TDS": "Amoxicillin",
        "Tab Pantocld OD morning": "Pantoprazole",
        "Tab Cetrizine HS": "Cetirizine",
        "Tab Azithromycim 500 OD": "Azithromycin",
        "Tab Metformim 500 BD": "Metformin",
        "Tab Amlodipim 5 OD": "Amlodipine",
        "Tab Atorvastatim 10 HS": "Atorvastatin",
        "Tab Omeprazol 20 OD": "Omeprazole",
        "Tab Pregabalim 75 BD": "Pregabalin",
    }
    for text, expected in cases.items():
        top = _top(text)
        assert top and top["suggestion"] == expected, (text, top)
        assert top["needs_confirmation"] is True
        # Confirming must insert text the explainer actually recognises.
        assert explain_prescription("Tab " + top["use_text"] + " OD")["count"] >= 1


def test_exact_names_and_plain_words_not_suggested():
    assert suggest_medicines("Tab Dolo 650 1-0-1")["count"] == 0
    assert suggest_medicines("Tab Losartan 50 OD")["count"] == 0
    assert suggest_medicines(
        "Doctor advice review after 5 days morning night food")["count"] == 0
    assert suggest_medicines("xyzqwerty asdfgh")["count"] == 0
    assert suggest_medicines("")["count"] == 0


def test_suggestions_never_explain_or_echo_dose():
    out = suggest_medicines("Tab Paracetarnol 500 BD")
    assert "medicines" not in out and "purpose" not in str(out)
    assert "500" not in str(out["suggestions"])


def test_frontend_handwriting_wiring():
    # Multi-pass handwriting OCR exists and is used for prescriptions,
    # with adaptive thresholding for faint pen strokes.
    assert "recognizeHandwriting" in OCR and "threshold" in OCR
    assert "SPARSE_TEXT" in OCR and "lowWords" in OCR
    assert "recognizeHandwriting(f" in APP
    assert "rxHandwriting" in APP and "acceptRxSuggestion" in APP
    assert "/api/prescription/suggest" in API
    # Suggestions are shown for confirmation, never auto-explained:
    # loading suggestions must not set a prescription result.
    assert "setRxResult(await api.prescriptionSuggest" not in APP
    rx = LOCALES["prescription"]
    assert rx["handwriting"] and rx["suggestionsHelp"] and rx["useName"]
    assert "handwriting" in rx["uploadHelp"]


def test_backend_routes_exist():
    for name in ("app.py", "server.py"):
        src = (ROOT / "backend" / name).read_text()
        assert "/api/prescription/suggest" in src, name
        assert "suggest_medicines" in src, name


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
    print("all handwriting tests passed")
