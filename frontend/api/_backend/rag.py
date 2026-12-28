"""Retrieval-augmented explanations over the curated knowledge base.

How it works (RAG, grounded by construction):
  1. RETRIEVE — the KB (321 lab parameters + 515 medicines) is chunked
     into small passages (meaning / possible reasons / next steps /
     medicine purpose / timing / cautions) and indexed with BM25.
     A query built from the user's confirmed result (test name,
     category, low/high direction) or their typed question retrieves
     the most relevant passages.
  2. GENERATE — the explanation is composed ONLY from the retrieved
     passages, quoted with numbered citations. There is no free-form
     language model in this path, so the text cannot invent a fact,
     a diagnosis, or a dose that is not in the knowledge base.
  3. ABSTAIN — if retrieval confidence is low, or the question asks
     for a diagnosis, a dose, or emergency advice, the system says so
     plainly and points to a doctor instead of answering.

Safety: educational only, never a diagnosis, never a dose or
medicine-change recommendation. The rule engine (printed range
first) and user confirmation stay authoritative; RAG only explains.
"""
import math
import re
from collections import Counter

from kb import PARAMS
from prescription import MEDS

DISCLAIMER = ("This explanation is retrieved from our medical knowledge "
              "base for education only — it is not a diagnosis. Please "
              "confirm with a doctor.")

_STOP = set("the a an and or of to in is are was were be been it its this "
            "that with for on as at by from if you your i me my we our "
            "what why how when which who can could should would do does "
            "did have has had not no yes best good under over near kis liye hai "
            "kya ka ki ke me mera meri mujhe batao hota hoti hain tha thi".split())
_TOKEN = re.compile(r"[a-z0-9]+")


def _tokens(text):
    return [t for t in _TOKEN.findall((text or "").lower())
            if t not in _STOP and len(t) > 1 and not t.isdigit()]


def _chunks():
    """KB -> citable passages. Each chunk keeps its source identity so
    every sentence in an explanation can be traced back."""
    out = []
    for p in PARAMS.values():
        base = {"kind": "lab", "ref_id": p["id"], "title": p["name"],
                "category": p["category"], "aliases": p["aliases"]}
        out.append({**base, "field": "meaning",
                    "text": p["meaning"],
                    "index_text": f"{p['name']} {' '.join(p['aliases'])} "
                                  f"{p['category']} {p['meaning']}"})
        for field, label in (("low_reasons", "low"), ("high_reasons", "high")):
            reasons = [r for r in p[field] if r and r != "—"]
            if reasons:
                out.append({**base, "field": field,
                            "text": "; ".join(reasons),
                            "index_text": f"{p['name']} {label} "
                                          f"{' '.join(p['aliases'])} "
                                          f"{' '.join(reasons)}"})
        tips = [t for t in p["control"] if t and t != "—"]
        if tips:
            out.append({**base, "field": "control",
                        "text": "; ".join(tips),
                        "index_text": f"{p['name']} next steps control "
                                      f"{' '.join(tips)}"})
    for generic, aliases, purpose, timing, cautions in MEDS:
        base = {"kind": "medicine", "ref_id": generic.lower(),
                "title": generic, "category": "Medicine",
                "aliases": aliases}
        out.append({**base, "field": "purpose", "text": purpose,
                    "index_text": f"{generic} {' '.join(aliases)} {purpose}"})
        if timing:
            out.append({**base, "field": "timing", "text": timing,
                        "index_text": f"{generic} timing when take {timing}"})
        if cautions:
            out.append({**base, "field": "cautions",
                        "text": "; ".join(cautions),
                        "index_text": f"{generic} caution warning "
                                      f"{' '.join(cautions)}"})
    for i, c in enumerate(out):
        c["chunk_id"] = f"kb-{i}"
    return out


_CHUNKS = _chunks()
_DOC_TOKENS = [_tokens(c["index_text"]) for c in _CHUNKS]
_DF = Counter()
for toks in _DOC_TOKENS:
    _DF.update(set(toks))
_N = len(_CHUNKS)
_AVG_LEN = sum(len(t) for t in _DOC_TOKENS) / max(_N, 1)
_TF = [Counter(t) for t in _DOC_TOKENS]


def retrieve(query, k=5, kind=None):
    """BM25 (k1=1.5, b=0.75) over KB chunks -> [(score, chunk), ...]."""
    q = _tokens(query)
    if not q:
        return []
    scores = []
    for i, tf in enumerate(_TF):
        if kind and _CHUNKS[i]["kind"] != kind:
            continue
        dl = len(_DOC_TOKENS[i]) or 1
        s = 0.0
        for term in q:
            f = tf.get(term, 0)
            if not f:
                continue
            idf = math.log(1 + (_N - _DF[term] + 0.5) / (_DF[term] + 0.5))
            s += idf * f * 2.5 / (f + 1.5 * (0.25 + 0.75 * dl / _AVG_LEN))
        if s > 0:
            c = _CHUNKS[i]
            ql = " " + (query or "").lower() + " "
            # Exact test/medicine name or alias in the query is the
            # strongest signal — "hemoglobin low" must rank Hemoglobin
            # above HbA2/HbF chunks that merely mention the word.
            phrases = [c["title"].lower()] + [a.lower() for a in c["aliases"]]
            if any(len(p) >= 3 and f" {p} " in ql.replace("?", " ")
                   .replace(".", " ").replace(",", " ") for p in phrases):
                s += 4.0
            if c["field"] == "low_reasons" and " low " in ql:
                s += 2.0
            if c["field"] == "high_reasons" and " high " in ql:
                s += 2.0
            if c["field"] in ("meaning", "purpose") and any(
                    w in ql for w in (" what ", " meaning ", " kis liye ",
                                      " kya hai ")):
                s += 2.0
            scores.append((round(s, 3), c))
    scores.sort(key=lambda x: -x[0])
    return scores[:k]


def _cite(chunk, n):
    return {"n": n, "chunk_id": chunk["chunk_id"], "title": chunk["title"],
            "field": chunk["field"], "kind": chunk["kind"],
            "text": chunk["text"]}


def explain_card(card):
    """Grounded explanation for one confirmed result card.

    Retrieves the test's own meaning/reasons/next-steps passages plus
    related same-category tests, then composes text quoting only
    those passages, each sentence carrying its citation number."""
    direction = ("low" if card["status"].endswith("low") else
                 "high" if card["status"].endswith("high") else "normal")
    query = (f"{card['name']} {card['category']} {direction} "
             f"{card.get('meaning', '')}")
    hits = retrieve(query, k=12, kind="lab")
    own = [c for _, c in hits if c["ref_id"] == card["id"]]
    # Always ground in the test's own passages, in reading order.
    order = {"meaning": 0, "low_reasons": 1, "high_reasons": 1, "control": 2}
    want = {"meaning", "control"} | (
        {f"{direction}_reasons"} if direction != "normal" else set())
    own = sorted((c for c in _CHUNKS
                  if c["kind"] == "lab" and c["ref_id"] == card["id"]
                  and c["field"] in want),
                 key=lambda c: order[c["field"]])
    related, seen = [], {card["id"]}
    for _, c in hits:
        if c["ref_id"] not in seen and c["category"] == card["category"]:
            seen.add(c["ref_id"])
            related.append(c)
        if len(related) >= 3:
            break
    used = own + related
    citations = [_cite(c, i + 1) for i, c in enumerate(used)]
    parts = []
    for i, c in enumerate(own):
        label = {"meaning": "What it is",
                 "low_reasons": "Possible reasons it can be low",
                 "high_reasons": "Possible reasons it can be high",
                 "control": "General next steps"}[c["field"]]
        parts.append(f"{label}: {c['text']} [{i + 1}]")
    if related:
        names = ", ".join(
            f"{c['title']} [{len(own) + j + 1}]"
            for j, c in enumerate(related))
        parts.append(f"Related {card['category']} tests your doctor may "
                     f"look at together: {names}.")
    return {"text": " ".join(parts), "citations": citations,
            "retrieved": len(used), "method": "bm25-kb-rag",
            "disclaimer": DISCLAIMER}


_DOSE = re.compile(r"\b(dose|dosage|how much|how many (mg|tablet|ml)|"
                   r"mg should|take \d|increase|decrease|stop taking|"
                   r"start taking|which medicine should)\b", re.I)
_DIAGNOSIS = re.compile(r"\b(do i have|am i suffering|diagnos|"
                        r"is it (cancer|diabetes|tb|dengue)|"
                        r"what disease)\b", re.I)
_EMERGENCY = re.compile(r"\b(chest pain|breathless|difficulty breathing|"
                         r"unconscious|severe bleeding|suicid|"
                         r"heart attack|stroke)\b", re.I)
# Below this BM25 score the retrieved passages are too weak to answer
# from; abstain instead of guessing. Tuned on KB queries (exact test /
# medicine names score >> 3; unrelated text scores ~0-1).
_MIN_SCORE = 2.0


def answer_question(question):
    """Free-text question -> extractive, cited answer or honest abstain."""
    q = (question or "").strip()
    if not q:
        return {"ok": False, "code": "empty_question",
                "answer": "Please type a question about a test or medicine.",
                "citations": [], "disclaimer": DISCLAIMER}
    if _EMERGENCY.search(q):
        return {"ok": False, "code": "emergency",
                "answer": "This sounds urgent. Please contact a doctor or "
                          "emergency service now — this tool cannot help "
                          "with emergencies.",
                "citations": [], "disclaimer": DISCLAIMER}
    if _DOSE.search(q):
        return {"ok": False, "code": "dose_not_answered",
                "answer": "I cannot advise on dose or on starting, stopping "
                          "or changing a medicine. Please ask your doctor "
                          "or pharmacist.",
                "citations": [], "disclaimer": DISCLAIMER}
    hits, seen_titles = [], {}
    for score, c in retrieve(q, k=12):
        if seen_titles.get(c["title"], 0) >= 2:
            continue
        seen_titles[c["title"]] = seen_titles.get(c["title"], 0) + 1
        hits.append((score, c))
        if len(hits) == 4:
            break
    # Coverage gate: most content words must actually appear in the
    # retrieved passages, else it is an unrelated question that only
    # matched a stray common word ("best cricket bat" -> "best").
    q_terms = set(_tokens(q))
    covered = set()
    for _, c in hits:
        covered |= q_terms & set(_tokens(c["index_text"]))
    if (not hits or hits[0][0] < _MIN_SCORE or not q_terms
            or len(covered) / len(q_terms) < 0.34):
        return {"ok": False, "code": "not_in_knowledge_base",
                "answer": "I do not have reliable information about that in "
                          "my knowledge base, so I will not guess. Please "
                          "ask your doctor.",
                "citations": [], "disclaimer": DISCLAIMER}
    citations = [_cite(c, i + 1) for i, (_, c) in enumerate(hits)]
    parts = [f"{c['title']}: {c['text']} [{i + 1}]"
             for i, (_, c) in enumerate(hits)]
    prefix = ("I cannot diagnose you. Here is general information from "
              "the knowledge base: " if _DIAGNOSIS.search(q) else "")
    return {"ok": True, "code": "answered",
            "answer": prefix + " ".join(parts),
            "citations": citations,
            "retrieval_scores": [s for s, _ in hits],
            "method": "bm25-kb-rag", "disclaimer": DISCLAIMER}


def stats():
    return {"chunks": _N,
            "lab_chunks": sum(1 for c in _CHUNKS if c["kind"] == "lab"),
            "medicine_chunks": sum(1 for c in _CHUNKS
                                   if c["kind"] == "medicine"),
            "method": "bm25-kb-rag"}
