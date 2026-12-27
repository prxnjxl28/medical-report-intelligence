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
from engine import analyze, parse_report_text
from extract import extract_upload, MAX_UPLOAD_BYTES
from prescription import explain_prescription, explain_prescription_upload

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
    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers()
        self.wfile.write(b)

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
            length = int(self.headers.get("Content-Length", 0))
            if length > MAX_UPLOAD_BYTES + 1024 * 1024:
                return self._json({"error": "File 10 MB se badi hai."}, 413)
            raw = self.rfile.read(length) if length else b""
            ctype = self.headers.get("Content-Type", "")
            if self.path in ("/api/upload", "/api/prescription/upload"):
                if "multipart/form-data" in ctype:
                    parts = parse_multipart(raw, ctype)
                    filename, data = parts.get("file", ("", b""))
                else:
                    body = json.loads(raw or b"{}")
                    filename = body.get("filename", "")
                    data = base64.b64decode(body.get("data_base64", ""))
                if self.path == "/api/prescription/upload":
                    result = explain_prescription_upload(data, filename)
                    return self._json(
                        result, 200 if result["ok"] or result.get("warning") else 400)
                result = extract_upload(data, filename)
                if result.get("text"):
                    result["values"] = parse_report_text(result["text"])
                else:
                    result["values"] = {}
                return self._json(result, 200 if result["ok"] or result.get("warning") else 400)
            body = json.loads(raw or b"{}")
            if self.path == "/api/analyze":
                self._json(analyze(body.get("values", {}),
                                   age=body.get("age"), sex=body.get("sex"),
                                   pregnant=bool(body.get("pregnant"))))
            elif self.path == "/api/parse":
                vals = parse_report_text(body.get("text", ""))
                self._json({"values": vals,
                            "note": "Values confirm karo — OCR/paste me galti ho sakti hai."})
            elif self.path == "/api/prescription":
                self._json(explain_prescription(body.get("text", "")))
            else:
                self._json({"error": "not found"}, 404)
        except Exception as e:
            self._json({"error": str(e)}, 400)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print("Medical Report Intelligence MVP -> http://localhost:8000")
    ThreadingHTTPServer(("0.0.0.0", 8000), H).serve_forever()
