# Medical Report Intelligence

Medical Report Intelligence explains laboratory reports and prescriptions in simple language: what is normal, what is high or low, possible reasons for abnormal values, and practical steps that may help control them.

**This is an educational tool, not a diagnostic service.** Every result includes a disclaimer advising users to confirm findings with a doctor. Critical values are flagged as urgent. The application never recommends medicines or dosages.

## Getting Started — React, Vite, and FastAPI

```bash
# Backend (FastAPI)
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cd backend && ../.venv/bin/uvicorn app:app --port 8000

# Frontend development server (Vite on port 5173; /api proxies to port 8000)
cd frontend && npm install && npm run dev

# Production build
cd frontend && npm run build
```

In production, FastAPI serves the built frontend from `frontend/dist`. The zero-dependency server described below serves the same build when it is present.

The React interface (`frontend/src/App.jsx`) opens with two choices — **Understand a report** and **Explain a prescription**. The report flow is one step per screen: add a report (upload, paste, demo, or manual entry), age and sex (with pregnancy), confirm every value against its source line from the report, then results. Analysis never runs before the user confirms. Results show a rotatable 3D particle body with status markers (whole-body markers such as CRP glow across the whole body, with no organ spot), a draggable bottom sheet with value, unit, range bar, possible reasons, next steps and the source line, plus a plain list view, overview counts, urgent alerts, and saved trends. All user-facing text is plain English, held in `frontend/src/locales/en.json` and rendered through i18next/react-i18next (`frontend/src/i18n.js`); backend messages, errors, and analysis output are English too. The single-file fallback interface is preserved as `frontend/legacy.html` and is served by `server.py` when no frontend build is available.

The FastAPI wrapper (`backend/app.py`) adds `GET /api/health` and otherwise preserves the endpoints, response shapes, and status codes of `server.py`. CORS is enabled only for the Vite development server.

## Getting Started — Zero-Dependency Server

```bash
cd backend && python3 server.py   # http://localhost:8000

python3 ../tests/test_engine.py
python3 ../tests/test_extract_prescription.py
python3 ../tests/test_ocr_kb_meds.py
python3 ../tests/test_maximise.py
python3 ../tests/test_scale.py
../.venv/bin/python ../tests/test_fastapi_app.py
```

The test suite contains 54 test functions across 8 files, 245 hand-written scale cases (110 parsing, 40 status, 82 medicine, 10 dose-safety, and 3 safety cases), and an integrity sweep across all 321 parameters and 515 medicines.

### Optional Tools

Optional tools are used automatically when available, with graceful fallbacks otherwise:

- `pdftotext` (Poppler) for PDF text extraction, with a pure-Python fallback.
- `tesseract` or `rapidocr-onnxruntime` for photo and scanned-PDF OCR. When neither is available, the interface clearly asks the user to paste text or upload a text-based PDF instead of failing silently.

OCR was verified live on a synthetic report image and a scanned PDF, correctly parsing 8 of 8 values in each case (RapidOCR, 28 December 2026).

## Features

- **Knowledge base:** 321 parameters covering complete blood count, blood sugar and HbA1c, lipids, liver and kidney function, electrolytes and blood gases, thyroid, vitamins and minerals, vitals, inflammation and cardiac markers, hormones, coagulation, autoimmune markers, tumour markers, urine tests, infections, respiratory tests, pancreas and gastrointestinal tests, bone health, cerebrospinal fluid, fertility, pregnancy, and drug levels. Each entry includes a normal range, a plain-language explanation, possible reasons for low and high values, and control tips (`backend/kb.py`, `backend/kb_extra.py`, `backend/kb_extra2.py`). Qualitative tests such as HIV and HBsAg are intentionally excluded; only numeric results are supported. Index, titre, and score-based tests include a caveat that interpretation depends on the laboratory's scale.
- **Age-, sex-, and pregnancy-specific ranges:** Profile-based range overrides for 51 parameters (female, male, child, teenager, senior, and pregnancy — for example, female haemoglobin, paediatric creatinine and alkaline phosphatase, pregnancy TSH and haemoglobin, and female testosterone). The interface collects age, sex, and pregnancy status and shows which range profile was applied. A range printed on the report itself always takes priority: the parser extracts it (two-sided, one-sided such as `<50`, bracketed, and labelled desirable/sufficiency bands), converts it with the same unit factor as the value, shows it on the confirm step, and the rule engine assesses against it (`backend/engine.py`).
- **Rule engine:** Classifies each value as normal, borderline, attention, or critical, prioritising the range printed on the report (`backend/engine.py`).
- **PDF upload:** Text extraction via `pdftotext -layout`, with a pure-Python fallback extractor (FlateDecode with Tj/TJ operators) and a clear warning for scanned PDFs (`backend/extract.py`).
- **Photo OCR (live):** Report and prescription photos are read **on the user's device** with Tesseract.js (WASM, lazy-loaded only when a photo is chosen; greyscale/contrast preprocessing and upscaling in `frontend/src/ocr.js`). Only the extracted text is sent to `/api/parse` or shown for medicine-name checking — the photo itself is not uploaded on this path, which is why photo OCR works on the live site even though the production server has no OCR engine. The OCR engine/core/English data download once from the jsDelivr CDN (pinned by the `tesseract.js` version); no image data goes to the CDN. If on-device reading fails, the consent-gated server upload is the fallback (server-side Tesseract/RapidOCR when installed, otherwise a structured `ocr_unavailable` response). Verified 28 December 2026 on a synthetic report photo: 8 of 8 lines read correctly and 8 of 8 values parsed. Handwriting can still be misread — confirmation is always required.
- **Scanned PDF OCR:** When a PDF contains no extractable text, the first five pages are rendered with `pdftoppm` and passed through OCR. Clear guidance is returned when the required tools are unavailable.
- **User confirmation step:** Values extracted from uploads or OCR are shown for review and are never analysed automatically. Analysis runs only after the user confirms the values against the original report.
- **Prescription explanation:** Explains the purpose of 515 common medicines available in India, including brand aliases (for example Dolo, Pantocid, Telma, Glycomet, Monocef, Concor, Levipil, Sporidex, Gleevec, and Keytruda), and the meaning of timing codes such as 1-0-1, OD, BD, TDS, HS, and SOS. **Dosages are never echoed or recommended in explanations** (`backend/prescription.py`, `backend/meds_extra.py`, `backend/meds_extra2.py`). Combination medicines such as Taxim-O and Foracort are recognised separately from their individual components through overlap suppression. Alias patterns are precompiled so matching remains fast as the knowledge base grows.
- **Prescription photo OCR:** `POST /api/prescription/upload` accepts a photo or PDF, extracts the text, and explains the medicines found. The extracted text is shown so the user can confirm medicine names (`needs_user_confirmation`), together with a warning that handwriting may be misread. The interface includes a file upload in the prescription section.
- **Handwritten prescription mode:** Prescription photos default to handwriting mode — on-device OCR runs several passes (contrast and adaptive-threshold preprocessing, which keeps faint pen strokes, under different page segmentation), scores each pass by per-word confidence, keeps the best, and flags low-confidence words for checking (`recognizeHandwriting` in `frontend/src/ocr.js`). Because handwriting OCR garbles names ("Paracetarnol", "Pantocld"), `POST /api/prescription/suggest` fuzzy-matches near-miss tokens against all 515 medicines / 1,538 aliases with handwriting-confusion normalisation (rn→m, vv→w) and returns **confirm-first suggestions only** — ambiguous near-misses show alternatives, nothing is corrected or explained until the user confirms the name against the paper prescription, and doses are never echoed (`suggest_medicines` in `backend/prescription.py`, `tests/test_handwriting.py`). Honest limit: Tesseract is print-trained, so very poor doctor handwriting will still misread; the suggestion layer recovers near-misses, it does not make handwriting OCR perfect. Real-handwriting accuracy needs consented sample prescriptions to measure.
- **Report parser:** Automatically extracts values and printed reference ranges from pasted or OCR-derived report text, including blood pressure readings such as 138/88, plural absolute CBC counts, `Glucose (F)` heading + Fasting rows, urine reaction/specific gravity, and urine microscopy intervals such as Pus Cells 2-3/HPF (shown as the midpoint 2.5, with the original interval kept in the source line for confirmation).
- **Interface:** React and Vite (`frontend/src/App.jsx`) with upload, paste, manual, and demo entry; a prescription section; red–amber–green result cards; overview counts; an urgent-results banner; saved results with trend indicators; and disclaimers at the top and bottom. The legacy interface remains available at `frontend/legacy.html`.
- **API:** `GET /api/params`; `POST /api/analyze` with `{values, age?, sex?, pregnant?}`; `POST /api/parse` (returns `values`, `sources`, and printed `ranges`); `POST /api/upload` (multipart `file=` or JSON `{filename, data_base64}`, 10 MB limit); `POST /api/prescription` with `{text}`; and `POST /api/prescription/upload` (multipart or JSON base64).

## 3D Body Hero

The hero section renders a particle human figure with React Three Fiber, sampled from a single smooth, continuous human mesh (`frontend/public/human.glb`, one connected component including neck, joints, hands, and feet). The mesh can be regenerated with `node frontend/tools/generate-human-glb.mjs` (signed distance field with marching tetrahedra).

Dragging rotates the figure. Tapping the Blood or Pancreas marker flies the camera to that region and opens a draggable bottom sheet showing the value, unit, a range bar with the normal band highlighted, and a one-line explanation. CRP is shown as a whole-body marker — the entire figure glows in its status colour — because inflammation is not localised to one spot.

## Privacy and Technical Safety

- **Consent before upload:** both upload flows require ticking a consent box;
  the API rejects uploads without `consent=true` (HTTP 403).
- **Files deleted after reading:** uploads are processed in memory or a
  temporary directory that is removed as soon as reading finishes. Nothing
  is stored on the server (`file_deleted: true, stored: false` in responses),
  and the browser clears the chosen file after each upload.
- **No report text in logs:** neither server logs request bodies or report /
  prescription text; error responses are generic and never echo input.
  For FastAPI, run uvicorn with `--no-access-log` to also drop request paths.
- **Delete saved data:** trend data lives only in the browser's localStorage;
  "Delete saved data" on the home and results screens removes it.
- **File limits:** 10 MB maximum; type is checked by magic bytes (PDF, PNG,
  JPG, WebP, GIF, BMP, TIFF, HEIC) — renamed files are rejected. Pasted text
  is capped at 200,000 characters.
- **Rate limiting:** per-IP sliding window — 10 uploads/minute and
  60 API requests/minute by default (`MRI_RATE_UPLOAD` / `MRI_RATE_API`
  env vars), returning HTTP 429 with `Retry-After`.
- **Clear OCR failures:** responses carry a `code` (`ocr_unavailable`,
  `ocr_failed`, `no_text_found`, `unsupported_type`, `file_too_large`,
  `consent_required`, `rate_limited`) and a plain-English message telling
  the user what to do next (clearer photo, paste text, or enter values).

## Roadmap

1. OCR accuracy testing on real-world photos (poor lighting, tilted reports) and handwritten prescriptions.
2. PostgreSQL storage, user accounts, and report history charts.
3. Hindi voice explanations and a dedicated flow for qualitative tests (for example HIV, HBsAg, and dengue rapid-card results).
4. Extraction accuracy testing against synthetic datasets.

## ML extraction model
Trained ensemble (`ml/train.py`, derived dataset `ml/dataset.csv.gz`, metrics `ml/metrics.json`, model `backend/ml_model.json`, 7 MB, pure-Python inference ~0.2 ms/line, no new dependencies) labels report/prescription lines lab_result / medicine / other for extraction routing, returned as `ml_lines` by `/api/parse` and `/api/prescription`, each with calibrated probabilities and a `needs_review` abstention flag for low-confidence lines. The ensemble is Complement Naive Bayes + Multinomial Naive Bayes + averaged perceptron over word 1-2gram, char 3-5gram and structural shape features (units, ranges, flags, dates, headers), with accent folding and OCR-confusable normalisation. Lab/other lines come from [lab-report-corpus v1.0.0](https://huggingface.co/datasets/mishrahimanshuedu/lab-report-corpus) by LifeFrom & Julian Caraulani (CC BY 4.0): 4,000 synthetic reports, split by report; medicine lines include RxHandBD real handwritten-prescription word labels (CC BY 4.0, grouped-by-word validation, official test). Train-only additions: KB-synthetic Indian lab lines (all 321 parameters), medicine lines (515 medicines), hard-negative headers/instructions, and OCR-noise augmentation. Temperatures, ensemble weights, calibration and the abstention threshold are selected on validation only; test is evaluated once after retraining on train+validation. Held-out test (13,049 lines): accuracy 99.87%, macro-F1 0.9952; at the abstention threshold, 96.8% of lines are auto-accepted at 99.97% accuracy and the rest are flagged for review. Stress tests on the same held-out lines: OCR-corrupted accuracy 99.69%, unit/range-stripped accuracy 99.74%. That is routing accuracy, not value-extraction or diagnostic accuracy. The model does not diagnose, interpret values, or recommend medicines/doses; the rule engine and user confirmation stay authoritative. Market launch still needs validation on consented real Indian reports/prescriptions and monitoring of the needs_review rate; synthetic-corpus scores must not be quoted as real-world accuracy.

## RAG explanations

Explanations are retrieval-augmented over the curated knowledge base (`backend/rag.py`): the 321 lab parameters and 515 medicines are chunked into 2,639 citable passages (meaning / possible reasons / next steps / purpose / timing / cautions) and indexed with BM25. For each confirmed result, retrieval uses the test name, category and low/high direction, and the explanation is composed only from the retrieved passages, quoted with numbered citations plus related same-category tests — there is no free-form language model in this path, so it cannot invent a fact, diagnosis or dose outside the knowledge base. `POST /api/explain {question}` answers free-text questions the same extractive, cited way, and abstains honestly when retrieval is weak or the question asks for a dose, a diagnosis, or emergency advice. Educational only; the rule engine (printed range first) and user confirmation stay authoritative.
