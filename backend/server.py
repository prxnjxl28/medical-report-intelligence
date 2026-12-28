"""Zero-dependency MVP server: python3 server.py -> http://localhost:8000
API: GET /api/params | POST /api/analyze {values} | POST /api/parse {text}
     POST /api/upload (multipart file=PDF/photo, or JSON {filename,data_base64})
     POST /api/prescription {text}
     POST /api/prescription/upload (multipart file=photo/PDF, or JSON base64)
          -> OCR text + explained medicines, user-confirm required
     POST /api/analyze {values, age?, sex?, pregnant?}
Upload/OCR values are returned for USER CONFIRMATION — never auto-analyzed.
Production path: same kb/engine behind FastAPI (see README)."""
import base64
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from kb import PARAMS
from engine import analyze, parse_report_text, parse_report_details
from extract import extract_upload
from ml_model import classify_lines
from prescription import explain_prescription, explain_prescription_upload, suggest_medicines
from rag import answer_question
from security import (AGE_ERROR, CONSENT_ERROR, GENERIC_ERROR, MAX_TEXT_CHARS,
                      MAX_UPLOAD_BYTES, TEXT_TOO_LARGE_ERROR, TOO_LARGE_ERROR,
                      RateLimiter, has_consent, rate_limit_error, valid_age)

# Privacy: report/prescription text is never logged (log_message is a
# no-op below) and uploads are memory/temp-dir only, deleted after read.
limiter = RateLimiter()
MAX_BODY_BYTES = MAX_UPLOAD_BYTES * 4 // 3 + 1024 * 1024  # base64 headroom

FRONT_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")
DIST = os.path.join(FRONT_DIR, "dist")
LEGACY = os.path.join(FRONT_DIR, "legacy.html")


def parse_multipart(body: bytes, content_type: str):
    """Minimal multipart/form-data parser -> {field: (filename, bytes)}.
    Enough for a single file upload; avoids the removed cgi module."""
    m = re.search(r"boundary=(.+)$", content_type or "")
    if not m:
        return {}
    boundary = m.group(1).strip().strip('"').encode()
    parts = {}
    for chunk in body.split(b"--" + boundary):
        if b"\r\n\r\n" not in chunk:
            continue
        head, data = chunk.split(b"\r\n\r\n", 1)
        data = data.rstrip(b"\r\n")
        if data.endswith(b"--"):
            data = data[:-2].rstrip(b"\r\n")
        name = re.search(rb'name="([^"]+)"', head)
        if not name:
            continue
        fname = re.search(rb'filename="([^"]*)"', head)
        parts[name.group(1).decode()] = (
            fname.group(1).decode() if fname else "", data)
    return parts


class H(BaseHTTPRequestHandler):
    def _json(self, obj, code=200, headers=None):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(b))); self.end_headers()
        self.wfile.write(b)

    def _rate(self, bucket):
        ok, retry = limiter.check(bucket, self.client_address[0])
        if ok:
            return False
        self._json(rate_limit_error(retry), 429, {"Retry-After": str(retry)})
        return True

    def do_GET(self):
        if self.path == "/api/params":
            self._json([{k: p[k] for k in ("id", "name", "category", "unit", "low", "high")}
                        for p in PARAMS.values()])
        elif self.path == "/" or self.path.startswith("/assets/") or self.path in ("/index.html", "/human.glb"):
            # Built React app (frontend/dist) if present, else legacy single-file UI.
            import mimetypes
            rel = "index.html" if self.path in ("/", "/index.html") else self.path.lstrip("/")
            fp = os.path.normpath(os.path.join(DIST, rel))
            if not (fp.startswith(os.path.normpath(DIST)) and os.path.isfile(fp)):
                fp = LEGACY if rel == "index.html" else None
            if not fp:
                return self._json({"error": "not found"}, 404)
            b = open(fp, "rb").read()
            self.send_response(200)
            ctype = "model/gltf-binary" if fp.endswith(".glb") else \
                (mimetypes.guess_type(fp)[0] or "text/html; charset=utf-8")
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        try:
            bucket = "upload" if self.path in (
                "/api/upload", "/api/prescription/upload") else "api"
            if self._rate(bucket):
                return
            length = int(self.headers.get("Content-Length", 0))
            if length > MAX_BODY_BYTES:
                return self._json(TOO_LARGE_ERROR, 413)
            raw = self.rfile.read(length) if length else b""
            ctype = self.headers.get("Content-Type", "")
            if self.path in ("/api/upload", "/api/prescription/upload"):
                if "multipart/form-data" in ctype:
                    parts = parse_multipart(raw, ctype)
                    consent = parts.get("consent", ("", b""))[1].decode(
                        "utf-8", "replace")
                    filename, data = parts.get("file", ("", b""))
                else:
                    body = json.loads(raw or b"{}")
                    consent = body.get("consent")
                    filename = body.get("filename", "")
                    if not has_consent(consent):
                        return self._json(CONSENT_ERROR, 403)
                    data = base64.b64decode(body.get("data_base64", ""),
                                            validate=True)
                if not has_consent(consent):
                    return self._json(CONSENT_ERROR, 403)
                try:
                    if self.path == "/api/prescription/upload":
                        result = explain_prescription_upload(data, filename)
                        return self._json(
                            result, 200 if result["ok"] or result.get("warning") else 400)
                    result = extract_upload(data, filename)
                finally:
                    del data  # memory/temp only — deleted after reading
                result.update(parse_report_details(result["text"]) if result.get("text")
                              else {"values": {}, "sources": {}, "ranges": {}})
                return self._json(result, 200 if result["ok"] or result.get("warning") else 400)
            body = json.loads(raw or b"{}")
            if len(body.get("text") or "") > MAX_TEXT_CHARS:
                return self._json(TEXT_TOO_LARGE_ERROR, 413)
            if self.path == "/api/analyze":
                if not valid_age(body.get("age")):
                    return self._json(AGE_ERROR, 400)
                self._json(analyze(body.get("values", {}),
                                   age=body.get("age"), sex=body.get("sex"),
                                   pregnant=bool(body.get("pregnant"))))
            elif self.path == "/api/parse":
                self._json({**parse_report_details(body.get("text", "")), "ml_lines": classify_lines(body.get("text","")),
                            "note": "Please confirm the values — OCR or pasted text can contain errors."})
            elif self.path == "/api/explain":
                q = body.get("question", "")
                if len(q or "") > 500:
                    return self._json(TEXT_TOO_LARGE_ERROR, 413)
                self._json(answer_question(q))
            elif self.path == "/api/prescription":
                self._json({**explain_prescription(body.get("text", "")), "ml_lines": classify_lines(body.get("text",""))})
            elif self.path == "/api/prescription/suggest":
                self._json(suggest_medicines(body.get("text", "")))
            else:
                self._json({"error": "not found"}, 404)
        except Exception:
            # Generic only — never echo input (it may be report text).
            self._json(GENERIC_ERROR, 400)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print("Medical Report Intelligence MVP -> http://localhost:8000")
    ThreadingHTTPServer(("0.0.0.0", 8000), H).serve_forever()
