"""FastAPI wrapper — same API/UI contract as zero-dep server.py.

Run:  pip install -r requirements.txt
      uvicorn app:app --port 8000        (from backend/)
Dev frontend: cd ../frontend && npm run dev   (Vite proxies /api -> :8000)
Prod: npm run build, then this app serves frontend/dist at /.

Safety: educational tool, not diagnosis. Upload/OCR values are returned
for USER CONFIRMATION — never auto-analyzed. No dose is ever suggested.
"""
import base64
import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from kb import PARAMS
from engine import analyze, parse_report_text
from extract import extract_upload, MAX_UPLOAD_BYTES
from prescription import explain_prescription, explain_prescription_upload

app = FastAPI(title="Medical Report Intelligence",
              description="Educational only — not diagnosis. Doctor se confirm karo.")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


class AnalyzeIn(BaseModel):
    values: dict = {}
    age: float | None = None
    sex: str | None = None
    pregnant: bool = False


class TextIn(BaseModel):
    text: str = ""


@app.get("/api/health")
def health():
    return {"ok": True, "params": len(PARAMS),
            "disclaimer": "Educational tool hai, diagnosis nahi — doctor se confirm karo."}


@app.get("/api/params")
def params():
    return [{k: p[k] for k in ("id", "name", "category", "unit", "low", "high")}
            for p in PARAMS.values()]


@app.post("/api/analyze")
def analyze_route(body: AnalyzeIn):
    return analyze(body.values, age=body.age, sex=body.sex,
                   pregnant=bool(body.pregnant))


@app.post("/api/parse")
def parse_route(body: TextIn):
    return {"values": parse_report_text(body.text),
            "note": "Values confirm karo — OCR/paste me galti ho sakti hai."}


@app.post("/api/prescription")
def prescription_route(body: TextIn):
    return explain_prescription(body.text)


async def _read_upload(request: Request):
    """Multipart file= OR JSON {filename, data_base64} — same as server.py.
    Returns (filename, data, error_response)."""
    ctype = request.headers.get("content-type", "")
    if "multipart/form-data" in ctype:
        form = await request.form()
        f = form.get("file")
        if f is None or isinstance(f, str):
            return "", b"", JSONResponse({"error": "File nahi mili."}, status_code=400)
        data = await f.read()
        filename = f.filename or ""
    else:
        body = await request.json()
        filename = body.get("filename", "")
        try:
            data = base64.b64decode(body.get("data_base64", ""))
        except Exception:
            return "", b"", JSONResponse({"error": "data_base64 galat hai."},
                                          status_code=400)
    if len(data) > MAX_UPLOAD_BYTES:
        return "", b"", JSONResponse({"error": "File 10 MB se badi hai."},
                                      status_code=413)
    return filename, data, None


@app.post("/api/upload")
async def upload_route(request: Request):
    filename, data, err = await _read_upload(request)
    if err:
        return err
    result = extract_upload(data, filename)
    result["values"] = parse_report_text(result["text"]) if result.get("text") else {}
    code = 200 if result["ok"] or result.get("warning") else 400
    return JSONResponse(result, status_code=code)


@app.post("/api/prescription/upload")
async def prescription_upload_route(request: Request):
    filename, data, err = await _read_upload(request)
    if err:
        return err
    result = explain_prescription_upload(data, filename)
    code = 200 if result["ok"] or result.get("warning") else 400
    return JSONResponse(result, status_code=code)


# Serve built React app if present (npm run build in ../frontend).
DIST = os.path.join(os.path.dirname(__file__), "..", "frontend", "dist")
if os.path.isdir(DIST):
    app.mount("/", StaticFiles(directory=DIST, html=True), name="frontend")
