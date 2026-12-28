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
from engine import analyze, parse_report_text, parse_report_details
from extract import extract_upload
from ml_model import classify_lines
from prescription import explain_prescription, explain_prescription_upload, suggest_medicines
from rag import answer_question, stats as rag_stats
from security import (AGE_ERROR, CONSENT_ERROR, GENERIC_ERROR, MAX_TEXT_CHARS,
                      MAX_UPLOAD_BYTES, TEXT_TOO_LARGE_ERROR, TOO_LARGE_ERROR,
                      RateLimiter, has_consent, rate_limit_error, valid_age)

# Privacy: report/prescription text and file contents are never logged.
# Do not add request-body logging middleware. Run uvicorn with
# --no-access-log if even request paths must not be recorded.
limiter = RateLimiter()

app = FastAPI(title="Medical Report Intelligence",
              description="Educational only — not diagnosis. Please confirm with a doctor.")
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
    return {"ok": True, "params": len(PARAMS), "rag": rag_stats(),
            "disclaimer": "Educational tool only, not a diagnosis — please confirm with a doctor."}


@app.get("/api/params")
def params():
    return [{k: p[k] for k in ("id", "name", "category", "unit", "low", "high")}
            for p in PARAMS.values()]


def _rate(request: Request, bucket: str):
    ip = request.client.host if request.client else "unknown"
    ok, retry = limiter.check(bucket, ip)
    if ok:
        return None
    return JSONResponse(rate_limit_error(retry), status_code=429,
                        headers={"Retry-After": str(retry)})


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    # Generic only — exception text could contain report content.
    return JSONResponse(GENERIC_ERROR, status_code=500)


@app.post("/api/analyze")
def analyze_route(body: AnalyzeIn, request: Request):
    if (err := _rate(request, "api")):
        return err
    if not valid_age(body.age):
        return JSONResponse(AGE_ERROR, status_code=400)
    return analyze(body.values, age=body.age, sex=body.sex,
                   pregnant=bool(body.pregnant))


@app.post("/api/parse")
def parse_route(body: TextIn, request: Request):
    if (err := _rate(request, "api")):
        return err
    if len(body.text or "") > MAX_TEXT_CHARS:
        return JSONResponse(TEXT_TOO_LARGE_ERROR, status_code=413)
    return {**parse_report_details(body.text), "ml_lines": classify_lines(body.text),
            "note": "Please confirm the values — OCR or pasted text can contain errors."}


class ExplainIn(BaseModel):
    question: str = ""


@app.post("/api/explain")
def explain_route(body: ExplainIn, request: Request):
    if (err := _rate(request, "api")):
        return err
    if len(body.question or "") > 500:
        return JSONResponse(TEXT_TOO_LARGE_ERROR, status_code=413)
    return answer_question(body.question)


@app.post("/api/prescription")
def prescription_route(body: TextIn, request: Request):
    if (err := _rate(request, "api")):
        return err
    if len(body.text or "") > MAX_TEXT_CHARS:
        return JSONResponse(TEXT_TOO_LARGE_ERROR, status_code=413)
    return {**explain_prescription(body.text), "ml_lines": classify_lines(body.text)}


@app.post("/api/prescription/suggest")
def prescription_suggest_route(body: TextIn, request: Request):
    """Handwriting-OCR near-miss medicine suggestions (confirm-first)."""
    if (err := _rate(request, "api")):
        return err
    if len(body.text or "") > MAX_TEXT_CHARS:
        return JSONResponse(TEXT_TOO_LARGE_ERROR, status_code=413)
    return suggest_medicines(body.text)


async def _read_upload(request: Request):
    """Multipart file= + consent=true, OR JSON {filename, data_base64,
    consent:true}. Consent is checked before the file is processed.
    Returns (filename, data, error_response). File bytes stay in memory
    only and are dropped by the caller after reading."""
    ctype = request.headers.get("content-type", "")
    if "multipart/form-data" in ctype:
        form = await request.form()
        if not has_consent(form.get("consent")):
            return "", b"", JSONResponse(CONSENT_ERROR, status_code=403)
        f = form.get("file")
        if f is None or isinstance(f, str):
            return "", b"", JSONResponse(
                {"ok": False, "code": "no_file",
                 "error": "No file was received."}, status_code=400)
        chunks, size = [], 0
        while chunk := await f.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                return "", b"", JSONResponse(TOO_LARGE_ERROR, status_code=413)
            chunks.append(chunk)
        data, filename = b"".join(chunks), f.filename or ""
    else:
        try:
            body = await request.json()
        except Exception:
            return "", b"", JSONResponse(GENERIC_ERROR, status_code=400)
        if not has_consent(body.get("consent")):
            return "", b"", JSONResponse(CONSENT_ERROR, status_code=403)
        filename = body.get("filename", "")
        encoded = body.get("data_base64", "")
        if len(encoded) > (MAX_UPLOAD_BYTES * 4 // 3) + 1024:
            return "", b"", JSONResponse(TOO_LARGE_ERROR, status_code=413)
        try:
            data = base64.b64decode(encoded, validate=True)
        except Exception:
            return "", b"", JSONResponse(
                {"ok": False, "code": "invalid_file_data",
                 "error": "The uploaded file data is invalid."}, status_code=400)
    if len(data) > MAX_UPLOAD_BYTES:
        return "", b"", JSONResponse(TOO_LARGE_ERROR, status_code=413)
    return filename, data, None


@app.post("/api/upload")
async def upload_route(request: Request):
    if (err := _rate(request, "upload")):
        return err
    filename, data, err = await _read_upload(request)
    if err:
        return err
    try:
        result = extract_upload(data, filename)
    finally:
        del data  # in-memory only; nothing was written to disk to keep
    details = parse_report_details(result["text"]) if result.get("text") else {"values": {}, "sources": {}, "ranges": {}}
    result.update(details)
    code = 200 if result["ok"] or result.get("warning") else 400
    return JSONResponse(result, status_code=code)


@app.post("/api/prescription/upload")
async def prescription_upload_route(request: Request):
    if (err := _rate(request, "upload")):
        return err
    filename, data, err = await _read_upload(request)
    if err:
        return err
    try:
        result = explain_prescription_upload(data, filename)
    finally:
        del data
    code = 200 if result["ok"] or result.get("warning") else 400
    return JSONResponse(result, status_code=code)


# Serve built React app if present (npm run build in ../frontend).
DIST = os.path.join(os.path.dirname(__file__), "..", "frontend", "dist")
if os.path.isdir(DIST):
    app.mount("/", StaticFiles(directory=DIST, html=True), name="frontend")
