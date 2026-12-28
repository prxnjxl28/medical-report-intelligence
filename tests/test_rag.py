"""RAG explanation tests: grounded, cited, safe, abstains."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from engine import analyze
from rag import answer_question, explain_card, retrieve, stats


def test_index_covers_kb():
    s = stats()
    assert s["chunks"] > 2000 and s["lab_chunks"] > 1000
    assert s["medicine_chunks"] > 1000


def test_card_explanation_is_cited_and_grounded():
    card = analyze({"hb": 9.5})["cards"][0]
    rag = card["rag"]
    assert rag["method"] == "bm25-kb-rag" and rag["citations"]
    # Every citation text quoted in the explanation comes from the KB.
    for cit in rag["citations"]:
        assert cit["text"] in rag["text"] or cit["title"] in rag["text"]
    assert "[1]" in rag["text"]
    assert "not a diagnosis" in rag["disclaimer"]


def test_direction_reasons():
    low = analyze({"hb": 9.5})["cards"][0]["rag"]["text"]
    high = analyze({"fbs": 140})["cards"][0]["rag"]["text"]
    assert "can be low" in low and "can be high" in high


def test_question_retrieval_ranks_exact_test_first():
    r = answer_question("why is hemoglobin low")
    assert r["ok"] and r["citations"][0]["title"] == "Hemoglobin"
    r = answer_question("what is creatinine")
    assert r["ok"] and r["citations"][0]["field"] == "meaning"


def test_safety_gates():
    assert answer_question(
        "how much paracetamol mg should I take")["code"] == "dose_not_answered"
    assert answer_question("chest pain since morning")["code"] == "emergency"
    r = answer_question("do I have diabetes")
    assert r["answer"].startswith("I cannot diagnose you")


def test_abstains_when_not_in_kb():
    assert answer_question(
        "best cricket bat under 5000")["code"] == "not_in_knowledge_base"
    assert answer_question("asdf qwer")["code"] == "not_in_knowledge_base"
    assert answer_question("")["code"] == "empty_question"


def test_retrieve_returns_scores():
    hits = retrieve("vitamin d low", k=3)
    assert hits and hits[0][1]["title"].startswith("Vitamin D")


if __name__ == "__main__":
    for name, fn in sorted(dict(globals()).items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
