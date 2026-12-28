"""Privacy & abuse controls shared by app.py (FastAPI) and server.py.

Rules enforced here / by callers:
- Uploads need explicit consent (consent=true) before any file is read.
- Files are processed in memory / a TemporaryDirectory that is deleted
  when reading finishes (see extract.py) — never stored on disk.
- Report/prescription text is never logged. Servers must not log
  request bodies; error responses are generic and never echo input.
- Upload size/type limits and per-IP rate limits on the API.
"""
import os
import threading
import time
from collections import defaultdict, deque

MAX_UPLOAD_BYTES = 10 * 1024 * 1024          # 10 MB decoded file
MAX_TEXT_CHARS = 200_000                     # paste / prescription text
ALLOWED_TYPES_LABEL = "PDF, PNG, JPG, WebP, GIF, BMP, TIFF or HEIC"

CONSENT_ERROR = {
    "ok": False, "code": "consent_required",
    "error": ("Please tick the consent box first. Your file is read once, "
              "then deleted — it is not stored or logged."),
}
TOO_LARGE_ERROR = {
    "ok": False, "code": "file_too_large",
    "error": "The file is larger than 10 MB — please upload a smaller file.",
}
UNSUPPORTED_ERROR = {
    "ok": False, "code": "unsupported_type",
    "error": f"That file type is not supported. Please upload a {ALLOWED_TYPES_LABEL} file.",
}
EMPTY_ERROR = {"ok": False, "code": "empty_file", "error": "The file is empty."}
TEXT_TOO_LARGE_ERROR = {
    "ok": False, "code": "text_too_large",
    "error": "That text is too long — please paste only the report or prescription text.",
}
AGE_ERROR = {
    "ok": False, "code": "invalid_age",
    "error": "Please enter an age between 0 and 120 years, or leave it blank.",
}


def valid_age(age) -> bool:
    """Age is optional; when given it must be a number from 0 to 120."""
    if age is None:
        return True
    if isinstance(age, bool) or not isinstance(age, (int, float)):
        return False
    return age == age and 0 <= age <= 120  # NaN fails the equality check


GENERIC_ERROR = {
    "ok": False, "code": "processing_failed",
    "error": "Sorry, that could not be processed. Please try again, or paste the text instead.",
}


def has_consent(value) -> bool:
    """Accept true / 'true' / '1' / 'yes' / 'on' (form checkbox)."""
    if value is True:
        return True
    return str(value or "").strip().lower() in ("true", "1", "yes", "on")


def rate_limit_error(retry_after: int) -> dict:
    return {"ok": False, "code": "rate_limited", "retry_after": retry_after,
            "error": (f"Too many requests. Please wait {retry_after} seconds "
                      "and try again.")}


class RateLimiter:
    """Sliding-window per-IP limiter. Limits are (requests, window_seconds)
    per bucket; env overrides: MRI_RATE_UPLOAD, MRI_RATE_API (per minute)."""

    def __init__(self, limits=None):
        upload = int(os.environ.get("MRI_RATE_UPLOAD", "10"))
        api = int(os.environ.get("MRI_RATE_API", "60"))
        self.limits = limits or {"upload": (upload, 60), "api": (api, 60)}
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, bucket: str, ip: str):
        """-> (allowed, retry_after_seconds)"""
        limit, window = self.limits[bucket]
        now = time.monotonic()
        with self._lock:
            q = self._hits[(bucket, ip or "unknown")]
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit:
                return False, max(1, int(window - (now - q[0])) + 1)
            q.append(now)
            return True, 0

    def reset(self):
        with self._lock:
            self._hits.clear()
