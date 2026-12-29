"""Web Push (VAPID) delivery. Keys come only from env:
VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY, VAPID_SUBJECT (mailto:...).
Without keys, delivery is a no-op and in-app notifications still work.
A delivered notification never marks a medicine taken.
"""
import json, os, time

def configured():
    return bool(os.environ.get("VAPID_PUBLIC_KEY") and os.environ.get("VAPID_PRIVATE_KEY"))

def _send_one(sub, payload):
    """Returns HTTP status (0 = network error). Imported lazily."""
    from pywebpush import webpush, WebPushException
    try:
        r = webpush(subscription_info=sub, data=json.dumps(payload),
                    vapid_private_key=os.environ["VAPID_PRIVATE_KEY"],
                    vapid_claims={"sub": os.environ.get("VAPID_SUBJECT", "mailto:admin@example.com")},
                    ttl=3600)
        return r.status_code
    except WebPushException as e:
        return e.response.status_code if e.response is not None else 0
    except Exception:
        return 0

def send_to_user(c, uid, title, body, kind="reminder", sender=None):
    """Push to all of a user's subscriptions. Deletes expired (404/410),
    retries once on transient failure. Returns counts; never raises."""
    result = {"sent": 0, "expired_removed": 0, "failed": 0, "skipped": 0}
    if not configured() and sender is None:
        result["skipped"] = 1; return result
    pref = c.execute("SELECT push_enabled,kinds FROM user_preferences WHERE user_id=?", (uid,)).fetchone()
    if pref is not None:
        if not pref["push_enabled"]:
            result["skipped"] = 1; return result
        try:
            kinds = json.loads(pref["kinds"] or "[]")
        except Exception:
            kinds = []
        if kinds and kind not in kinds:
            result["skipped"] = 1; return result
    sender = sender or _send_one
    for row in c.execute("SELECT * FROM push_subscriptions WHERE user_id=?", (uid,)).fetchall():
        try:
            keys = json.loads(row["keys"] or "{}")
        except Exception:
            keys = {}
        sub = {"endpoint": row["endpoint"], "keys": keys}
        status = sender(sub, {"title": title, "body": body, "kind": kind})
        if status == 0 or status >= 500:  # one retry on transient failure
            status = sender(sub, {"title": title, "body": body, "kind": kind})
        if status in (404, 410):
            c.execute("DELETE FROM push_subscriptions WHERE id=?", (row["id"],))
            result["expired_removed"] += 1
        elif 200 <= status < 300:
            result["sent"] += 1
        else:
            result["failed"] += 1
    return result
