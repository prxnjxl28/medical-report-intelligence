# Medical Report Intelligence — MVP

Report/prescription ke levels simple language me samjhata hai: kya normal hai,
kya badha/gata hai, possible reasons, aur control kaise kare.
**Educational tool hai, diagnosis nahi** — har output par doctor-confirm disclaimer,
critical values par urgent flag, dawai/dose kabhi suggest nahi karta.

## Chalao — React + Vite + FastAPI (naya, 28 Dec 2026)
```bash
# backend (FastAPI, wahi API contract jo server.py ka tha)
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
cd backend && ../.venv/bin/uvicorn app:app --port 8000
# frontend dev (Vite :5173, /api proxy -> :8000)
cd frontend && npm install && npm run dev
# prod: npm run build -> FastAPI (aur zero-dep server.py bhi)
# frontend/dist ko / par serve karta hai
```
React UI (`frontend/src/App.jsx`) me purani saari cheezein hain: upload/paste/
demo/manual, age/sex/pregnancy, cards/overview/urgent/trend, prescription
text+photo, upar-neeche safety disclaimer. Purana single-file UI
`frontend/legacy.html` me bacha hai (dist na ho to server.py wahi deta hai).
FastAPI wrapper `backend/app.py`: `/api/health` extra, baaki endpoints,
response shape aur status codes server.py jaise hi; CORS sirf Vite dev ke liye.

## Chalao (zero dependency, purana tareeka ab bhi chalta hai)
```bash
cd backend && python3 server.py   # http://localhost:8000
python3 ../tests/test_engine.py               # 6 tests
python3 ../tests/test_extract_prescription.py # 8 tests
python3 ../tests/test_ocr_kb_meds.py         # 5 tests (OCR live agar tesseract ho)
python3 ../tests/test_maximise.py             # 7 tests (counts/age-sex/Rx upload)
python3 ../tests/test_scale.py                # 245 hand-written cases + integrity sweep
../.venv/bin/python ../tests/test_fastapi_app.py  # 5 FastAPI contract tests
# kul 26 test functions + 245 scale cases (parse 110 + status 40 +
# medicine 82 + dose-safety 10 + safety 3) + har param/dawai ki
# integrity sweep (321 + 515) — sab pass
```
Optional tools (ho to auto-use, na ho to graceful fallback):
- `pdftotext` (poppler) — PDF text extraction; na ho to pure-Python fallback
- `tesseract` ya `rapidocr-onnxruntime` (pip) — photo/scanned-PDF OCR;
  dono na ho to UI saaf bolta hai "text paste karo / PDF do" (code change nahi chahiye).
  Live test verified: synthetic report image + scanned PDF dono se 8/8 values
  sahi parse hue (RapidOCR, 28 Dec 2026). Is machine par apt se tesseract
  install nahi ho paya (apt update network par atka) — RapidOCR fallback isiliye joda

## Kya hai MVP me
- **Knowledge base:** 321 parameters (CBC, Sugar/HbA1c, Lipid, Liver, Kidney,
  Electrolytes/ABG, Thyroid, Vitamins/Minerals, Vitals, Inflammation/Heart,
  Hormones, Coagulation, Autoimmune, Tumor Markers, Urine, Infection,
  Respiratory, Pancreas/GI, Bone, CSF, Fertility, Pregnancy, Drug Levels) —
  normal range, matlab, low/high ke possible reasons, control tips
  (`backend/kb.py` + `backend/kb_extra.py` + `backend/kb_extra2.py`).
  Qualitative tests (HIV/HBsAg) jaan-boojh kar nahi — sirf numeric;
  index/titre/score tests par lab-scale caveat meaning me likha hai
- **Age/sex/pregnancy ranges:** 51 params par profile override
  (female/male/child/teen/senior/pregnant — jaise female Hb 12-15.5,
  child creatinine/ALP, pregnancy TSH/Hb, female testosterone);
  UI me umar/sex/pregnancy input, card par range profile dikhta hai.
  Report ki printed range phir bhi sabse upar (`kb.get_range`)
- **Rule engine:** normal / borderline / attention / critical severity,
  report ki printed range ko priority (`backend/engine.py`)
- **PDF upload:** `pdftotext -layout`, fallback pure-Python extractor
  (FlateDecode + Tj/TJ) — scanned PDF par saaf warning (`backend/extract.py`)
- **Photo OCR:** tesseract ho to OCR (PIL grayscale preprocessing), na ho to
  structured `ocr_unavailable` + paste/PDF guidance — chup-chaap fail nahi.
  Synthetic report image par live OCR test `tests/test_ocr_kb_meds.py` me hai
- **Scanned PDF OCR:** text na mile to pdftoppm se pehle 5 page image bana ke
  OCR (`pdftoppm+ocr` method); tools na ho to saaf guidance
- **User-confirm step:** upload/OCR values sirf dikhti hain, auto-analyze
  kabhi nahi; user report se mila ke confirm kare tabhi analysis
- **Prescription explain:** 515 common India medicines (brand aliases samet —
  Dolo, Pantocid, Telma, Glycomet, Monocef, Concor, Levipil, Sporidex,
  Gleevec, Keytruda…) ka purpose + timing codes (1-0-1, OD/BD/TDS/HS/SOS…)
  ka matlab; **dose explanation me kabhi echo/recommend nahi hota**
  (`backend/prescription.py` + `backend/meds_extra.py` +
  `backend/meds_extra2.py`). Combo dawai (Taxim-O, Foracort) single se
  alag pehchani jati hai — overlap suppression hai. Badi KB par bhi tez
  rahe isliye alias regex precompile hote hain (`engine.py`/`prescription.py`)
- **Prescription photo OCR → explain:** `POST /api/prescription/upload`
  photo/PDF leta hai, OCR/text nikaal ke dawai samjhata hai; OCR text
  user ko naam confirm karne ke liye dikhta hai (`needs_user_confirmation`),
  haath ki likhai galat padhne ki warning ke saath. UI me prescription
  card me file upload hai
- **Parser:** pasted/OCR report text se values auto-extract (BP 138/88 samet)
- **UI:** React+Vite (`frontend/src/App.jsx`) — upload/paste/manual/demo entry,
  prescription section, red-amber-green cards, overview counts, urgent banner,
  save karke trend ↑↓, disclaimer upar+neeche; legacy `frontend/legacy.html`
- **API:** `GET /api/params`, `POST /api/analyze {values, age?, sex?, pregnant?}`,
  `POST /api/parse`, `POST /api/upload` (multipart `file=` ya JSON
  `{filename, data_base64}`, 10 MB limit), `POST /api/prescription {text}`,
  `POST /api/prescription/upload` (multipart/JSON base64)

## Agle steps (plan file dekho)
1. Real (gande/tilted) photo reports + handwritten Rx par OCR accuracy test
   (is machine par OCR engine installed nahi — code ready, graceful fallback;
   `pip install rapidocr-onnxruntime` ya tesseract se live ho jayega)
2. Postgres + user accounts, report history charts (FastAPI + React port ho gaya)
3. Hindi voice explain; qualitative tests (HIV/HBsAg/dengue card) ka alag flow
4. Synthetic dataset (Kaggle/LabReport Replay) par extraction accuracy test
5. GitHub repo (`prxnjxl28/medical-report-intelligence`) me ye MVP merge/push

## 3D body hero
React Three Fiber particle figure sampled from one smooth continuous human
mesh (`frontend/public/human.glb`, single component, neck/joints/hands/feet).
Regenerate it with `node frontend/tools/generate-human-glb.mjs` (SDF +
marching tetrahedra). Drag rotates; tapping Blood/Pancreas flies the camera
there and opens the draggable bottom sheet (value, unit, normal-band range
bar, one-line explanation). CRP is a whole-body marker — the full figure
glows in its status colour, since inflammation is not localised to one spot.
