"""On-device photo OCR wiring guards. Run: python3 test_client_ocr.py

Live photo OCR runs in the browser (Tesseract.js WASM, lazy-loaded)
because the production server has no OCR engine. These checks stop a
regression back to server-only OCR, where photos could not be read
live at all.
"""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP = (ROOT / "frontend/src/App.jsx").read_text()
OCR = (ROOT / "frontend/src/ocr.js").read_text()
LOCALES = json.loads((ROOT / "frontend/src/locales/en.json").read_text())
PKG = json.loads((ROOT / "frontend/package.json").read_text())


def test_tesseract_dependency_and_lazy_load():
    assert "tesseract.js" in PKG["dependencies"]
    # Dynamic import only: OCR engine must not bloat the main bundle.
    assert "await import('tesseract.js')" in OCR
    assert "from 'tesseract.js'" not in APP


def test_photo_ocr_runs_before_server_upload():
    # Both report and prescription flows try on-device OCR first and
    # keep the consent-gated server upload only as a fallback.
    # Prescriptions use multi-pass handwriting OCR by default, with
    # single-pass printed OCR when handwriting mode is off.
    assert APP.count("recognizePhoto(f") == 2
    assert "recognizeHandwriting(f" in APP
    assert APP.index("recognizePhoto(f") < APP.index("api.upload(f")
    assert "api.prescriptionUpload(f" in APP


def test_ocr_output_needs_confirmation():
    # Report values go to the confirm step; prescription names are
    # shown for checking, never explained automatically.
    assert "api.parse(ocrText)" in APP
    assert "setRxResult(null)" in APP
    assert "confirmNote" in APP


def test_english_privacy_copy():
    assert "read on your device" in LOCALES["add"]["uploadHelp"]
    assert "read on your device" in LOCALES["prescription"]["uploadHelp"]
    assert LOCALES["privacy"]["ocrOnDevice"]
    assert "{{pct}}" in LOCALES["privacy"]["ocrReading"]
    assert LOCALES["prescription"]["ocrDone"]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
    print("all client-OCR tests passed")
