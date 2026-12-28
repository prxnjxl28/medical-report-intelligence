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

from security import MAX_UPLOAD_BYTES, TOO_LARGE_ERROR, UNSUPPORTED_ERROR, EMPTY_ERROR

CONFIRM_NOTE = ("Please confirm the values — extraction or OCR can make mistakes. "
                "Check them against your report before continuing.")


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


_PDF_ESCAPES = {ord("n"): b"\n", ord("r"): b" ", ord("t"): b"\t",
                ord("b"): b"\b", ord("f"): b"\f", ord("("): b"(",
                ord(")"): b")", ord("\\"): b"\\"}


def _pdf_unescape(s: bytes) -> str:
    """Decode a PDF literal string body in one pass (PDF 32000-1 §7.3.4.2).

    Handles \\n \\r \\t \\b \\f \\( \\) \\\\, octal escapes \\ddd
    (1-3 digits: \\050='(', \\051=')', \\052='*', \\056='.'), and a
    backslash-newline line continuation. Without the octal rule the
    digits leak into the text ("Urine Protein \\050Albumin\\051\\052")
    and the value parser reads 50/51/52 as lab results."""
    out = bytearray()
    i = 0
    while i < len(s):
        c = s[i]
        if c != 0x5C or i + 1 >= len(s):  # not a backslash escape
            out.append(c)
            i += 1
            continue
        nxt = s[i + 1]
        if nxt in _PDF_ESCAPES:
            out += _PDF_ESCAPES[nxt]
            i += 2
        elif 0x30 <= nxt <= 0x37:  # octal escape, up to 3 digits
            j = i + 1
            while j < min(i + 4, len(s)) and 0x30 <= s[j] <= 0x37:
                j += 1
            out.append(int(s[i + 1:j], 8) & 0xFF)
            i = j
        elif nxt in (0x0D, 0x0A):  # line continuation: swallow newline
            i += 2
            if nxt == 0x0D and i < len(s) and s[i] == 0x0A:
                i += 1
        else:  # unknown escape: the backslash is ignored (spec)
            out.append(nxt)
            i += 2
    return bytes(out).decode("latin-1", "replace")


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
            "OCR is not available on this server, so the photo could not be read. "
            "Please upload a text-based PDF, paste the report text, or enter values yourself.")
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
        except (subprocess.TimeoutExpired, OSError):
            return "", "ocr_failed", "OCR could not read this photo. Please try a clear, straight, well-lit photo, or paste the text instead."
        if r.returncode != 0:
            return "", "ocr_failed", "OCR could not read this photo. Please try a clear, straight, well-lit photo, or paste the text instead."
        return r.stdout.decode("utf-8", "replace"), "tesseract", None


def extract_scanned_pdf_text(data: bytes, max_pages: int = 5):
    """Scanned PDF -> pdftoppm page images -> tesseract OCR per page.
    -> (text, method, warning). Needs both tools; else honest guidance."""
    if not ocr_available() or not shutil.which("pdftoppm"):
        return "", "ocr_unavailable", (
            "No text could be read from this PDF. It may be a scanned PDF, and OCR is not "
            "available on this server. Please paste the report text or enter values yourself.")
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
        except (subprocess.TimeoutExpired, OSError):
            return "", "ocr_failed", "OCR could not read this scanned PDF. Please try a clear photo of each page, or paste the text instead."
        pages = sorted(p for p in os.listdir(td) if p.startswith("page"))
        if r.returncode != 0 or not pages:
            return "", "ocr_failed", "OCR could not read this scanned PDF. Please try a clear photo of each page, or paste the text instead."
        texts = []
        for page in pages:
            with open(os.path.join(td, page), "rb") as f:
                t, _m, _w = extract_image_text(f.read())
            if t.strip():
                texts.append(t)
        text = "\n".join(texts)
        warning = None
        if len(pages) >= max_pages:
            warning = f"Only the first {max_pages} pages were read — please upload the remaining pages separately."
        if not text.strip():
            warning = "OCR found no text in the scanned PDF. Please try a clear, straight photo, or paste the text instead."
        return text, "pdftoppm+ocr", warning


# ------------------------------------------------------------- Upload ----
def detect_kind(data: bytes, filename: str = "") -> str:
    """Type by magic bytes only — a renamed file cannot sneak through.
    filename is accepted for API compatibility and deliberately ignored."""
    if data[:5] == b"%PDF-":
        return "pdf"
    if data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff" \
            or data[:4] == b"GIF8" \
            or (data[:4] == b"RIFF" and data[8:12] == b"WEBP") \
            or data[:2] == b"BM" \
            or data[:4] in (b"II*\x00", b"MM\x00*") \
            or data[4:12] in (b"ftypheic", b"ftypheix", b"ftyphevc",
                              b"ftypmif1", b"ftypmsf1"):
        return "image"
    return "unknown"


def extract_upload(data: bytes, filename: str = "") -> dict:
    """Extract text from an uploaded report. Does NOT analyze — caller
    parses values and the user confirms them before analysis.
    The file is held in memory / a TemporaryDirectory only and is
    deleted as soon as reading finishes; it is never stored or logged."""
    if not data:
        return {**EMPTY_ERROR, "file_deleted": True, "stored": False}
    if len(data) > MAX_UPLOAD_BYTES:
        return {**TOO_LARGE_ERROR, "file_deleted": True, "stored": False}
    kind = detect_kind(data, filename)
    if kind == "unknown":
        return {**UNSUPPORTED_ERROR, "file_deleted": True, "stored": False}
    warning = None
    if kind == "pdf":
        text, method = extract_pdf_text(data)
        if not text.strip():
            # scanned/photo PDF: render pages to images and OCR them
            text, method, warning = extract_scanned_pdf_text(data)
    else:
        text, method, warning = extract_image_text(data)
    code = None
    if not text.strip():
        if method in ("ocr_unavailable", "ocr_failed"):
            code = method
        else:
            code = "no_text_found"
            if not warning:
                warning = ("No text could be read from this file. Please try a clear, "
                           "straight, well-lit photo, or paste the text instead.")
    return {"ok": bool(text.strip()), "kind": kind, "method": method,
            "code": code, "text": text, "warning": warning, "note": CONFIRM_NOTE,
            "needs_user_confirmation": True,
            "file_deleted": True, "stored": False}
