"""Upload text extraction: PDF + image OCR fallback. Zero/low dependency.

PDF: poppler `pdftotext -layout` if available, else a small pure-Python
fallback (FlateDecode streams + Tj/TJ text operators) so the MVP still
works on a bare machine. Scanned/image-only PDFs yield little/no text —
then OCR is needed (see below).

Image: `tesseract` CLI if installed (optional PIL preprocessing);
otherwise returns a structured ocr_unavailable result instead of failing
silently, so the UI can ask the user to paste text.

Safety: extraction is NEVER trusted directly. Callers must show the
extracted values/text and require user confirmation before analysis.
"""
import io
import os
import re
import shutil
import subprocess
import tempfile
import zlib

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB

CONFIRM_NOTE = ("Values confirm karo — extraction/OCR me galti ho sakti hai. "
                "Report se mila ke sahi karo, phir hi 'Report samjhao' dabao.")


# ---------------------------------------------------------------- PDF ----
def _pdf_text_pdftotext(data: bytes):
    exe = shutil.which("pdftotext")
    if not exe:
        return None
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "in.pdf")
        with open(src, "wb") as f:
            f.write(data)
        try:
            r = subprocess.run([exe, "-layout", src, "-"],
                               capture_output=True, timeout=60)
        except (subprocess.TimeoutExpired, OSError):
            return None
        if r.returncode != 0:
            return None
        return r.stdout.decode("utf-8", "replace")


def _pdf_unescape(s: bytes) -> str:
    s = (s.replace(b"\\(", b"(").replace(b"\\)", b")")
           .replace(b"\\\\", b"\\").replace(b"\\n", b"\n")
           .replace(b"\\r", b" "))
    return s.decode("latin-1", "replace")


def _pdf_text_pure_python(data: bytes) -> str:
    """Minimal extractor for text-based PDFs (no scanned images).
    Handles FlateDecode content streams and (text) Tj / [(..) n (..)] TJ."""
    chunks = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        raw = m.group(1).rstrip(b"\r\n")
        try:
            content = zlib.decompress(raw)
        except zlib.error:
            content = raw  # uncompressed stream
        if b"Tj" not in content and b"TJ" not in content:
            continue
        # split into text-showing operations, keep line breaks from Td/T*
        for op in re.finditer(
                rb"\((?:\\.|[^\\()])*\)\s*Tj"
                rb"|\[(?:[^\]])*\]\s*TJ"
                rb"|T\*|[-+0-9.]+\s+[-+0-9.]+\s+T[dD]", content):
            tok = op.group(0)
            if tok in (b"T*",) or tok.endswith((b"Td", b"TD")):
                chunks.append("\n")
            else:
                parts = re.findall(rb"\((?:\\.|[^\\()])*\)", tok)
                chunks.append("".join(_pdf_unescape(p[1:-1]) for p in parts))
                chunks.append("\n")
    return "".join(chunks)


def extract_pdf_text(data: bytes):
    """-> (text, method) ; method in {pdftotext, pure_python, none}"""
    text = _pdf_text_pdftotext(data)
    if text and text.strip():
        return text, "pdftotext"
    text = _pdf_text_pure_python(data)
    if text.strip():
        return text, "pure_python"
    return "", "none"


# -------------------------------------------------------------- Image ----
def _rapidocr_text(data: bytes):
    """Optional RapidOCR (pip rapidocr-onnxruntime) fallback -> text|None."""
    try:
        import numpy as np
        from PIL import Image
        from rapidocr_onnxruntime import RapidOCR
    except Exception:
        return None  # not installed
    try:
        img = Image.open(io.BytesIO(data)).convert("RGB")
        result, _ = RapidOCR()(np.array(img))
    except Exception:
        return ""  # installed but image unreadable/no text
    if not result:
        return ""
    # sort top-to-bottom, left-to-right so report lines stay in order
    result.sort(key=lambda r: (min(p[1] for p in r[0]), min(p[0] for p in r[0])))
    return "\n".join(r[1] for r in result)


def ocr_available() -> bool:
    if shutil.which("tesseract"):
        return True
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def extract_image_text(data: bytes):
    """-> (text, method, warning). OCR via tesseract, else RapidOCR."""
    exe = shutil.which("tesseract")
    if not exe:
        text = _rapidocr_text(data)
        if text is not None:
            return text, "rapidocr", None
        return "", "ocr_unavailable", (
            "Is server par OCR (tesseract/RapidOCR) installed nahi hai, "
            "isliye photo se text nahi nikal paya. Abhi ke liye report ka "
            "text paste karo, ya PDF upload karo. OCR chahiye to server par "
            "tesseract install karo (apt install tesseract-ocr) ya "
            "pip install rapidocr-onnxruntime — code auto-detect kar lega.")
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "in.img")
        payload = data
        try:  # optional PIL preprocessing: grayscale PNG helps OCR
            from PIL import Image
            img = Image.open(io.BytesIO(data)).convert("L")
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            payload, src = buf.getvalue(), os.path.join(td, "in.png")
        except Exception:
            pass  # tesseract can read most formats directly
        with open(src, "wb") as f:
            f.write(payload)
        try:
            r = subprocess.run([exe, src, "stdout", "--psm", "6"],
                               capture_output=True, timeout=120)
        except (subprocess.TimeoutExpired, OSError) as e:
            return "", "ocr_failed", f"OCR chala nahi: {e}"
        if r.returncode != 0:
            return "", "ocr_failed", "OCR chala nahi — saaf photo try karo ya text paste karo."
        return r.stdout.decode("utf-8", "replace"), "tesseract", None


def extract_scanned_pdf_text(data: bytes, max_pages: int = 5):
    """Scanned PDF -> pdftoppm page images -> tesseract OCR per page.
    -> (text, method, warning). Needs both tools; else honest guidance."""
    if not ocr_available() or not shutil.which("pdftoppm"):
        return "", "ocr_unavailable", (
            "PDF se text nahi nikla — ye scanned/photo PDF lagta hai, aur is "
            "server par OCR (tesseract/RapidOCR + pdftoppm) pura installed "
            "nahi hai. Abhi ke liye report ka text paste karo. OCR chahiye "
            "to server par tesseract install karo (apt install tesseract-ocr) "
            "ya pip install rapidocr-onnxruntime.")
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "in.pdf")
        with open(src, "wb") as f:
            f.write(data)
        try:
            r = subprocess.run(
                [shutil.which("pdftoppm"), "-png", "-r", "200",
                 "-f", "1", "-l", str(max_pages), src,
                 os.path.join(td, "page")],
                capture_output=True, timeout=120)
        except (subprocess.TimeoutExpired, OSError) as e:
            return "", "ocr_failed", f"Scanned PDF page-image nahi bana: {e}"
        pages = sorted(p for p in os.listdir(td) if p.startswith("page"))
        if r.returncode != 0 or not pages:
            return "", "ocr_failed", "Scanned PDF page-image nahi bana — saaf PDF/photo try karo ya text paste karo."
        texts = []
        for page in pages:
            with open(os.path.join(td, page), "rb") as f:
                t, _m, _w = extract_image_text(f.read())
            if t.strip():
                texts.append(t)
        text = "\n".join(texts)
        warning = None
        if len(pages) >= max_pages:
            warning = f"Sirf pehle {max_pages} page OCR hue hain — baki page alag upload karo."
        if not text.strip():
            warning = "Scanned PDF OCR se bhi text nahi nikla — saaf photo try karo ya text paste karo."
        return text, "pdftoppm+ocr", warning


# ------------------------------------------------------------- Upload ----
def detect_kind(data: bytes, filename: str = "") -> str:
    if data[:5] == b"%PDF-":
        return "pdf"
    if data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff" \
            or data[:4] in (b"GIF8", b"RIFF") or data[4:12] in (b"ftypheic", b"ftypheix"):
        return "image"
    ext = os.path.splitext(filename.lower())[1]
    if ext == ".pdf":
        return "pdf"
    if ext in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tiff", ".heic"):
        return "image"
    return "unknown"


def extract_upload(data: bytes, filename: str = "") -> dict:
    """Extract text from an uploaded report. Does NOT analyze — caller
    parses values and the user confirms them before analysis."""
    if not data:
        return {"ok": False, "error": "File khaali hai."}
    if len(data) > MAX_UPLOAD_BYTES:
        return {"ok": False, "error": "File 10 MB se badi hai — chhoti file bhejo."}
    kind = detect_kind(data, filename)
    warning = None
    if kind == "pdf":
        text, method = extract_pdf_text(data)
        if not text.strip():
            # scanned/photo PDF: render pages to images and OCR them
            text, method, warning = extract_scanned_pdf_text(data)
    elif kind == "image":
        text, method, warning = extract_image_text(data)
    else:
        return {"ok": False, "error": "Sirf PDF ya photo (PNG/JPG) upload karo."}
    if not text.strip() and not warning:
        warning = "Photo se text nahi nikla — saaf, seedhi photo try karo ya text paste karo."
    return {"ok": bool(text.strip()), "kind": kind, "method": method,
            "text": text, "warning": warning, "note": CONFIRM_NOTE,
            "needs_user_confirmation": True}
