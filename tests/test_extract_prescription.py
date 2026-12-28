import json
import os
import shutil
import sys
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from engine import parse_report_text
from extract import extract_upload, extract_pdf_text, _pdf_text_pure_python, ocr_available
from kb import PARAMS
from prescription import explain_prescription


def make_pdf(lines, compress=True):
    """Minimal one-page text PDF (no external deps) for tests."""
    content = "BT /F1 12 Tf 50 800 Td " + " ".join(
        f"({ln}) Tj 0 -18 Td" for ln in lines) + " ET"
    stream = zlib.compress(content.encode()) if compress else content.encode()
    filt = " /Filter /FlateDecode" if compress else ""
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + filt.encode() +
        b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF").encode()
    return out


REPORT_LINES = ["Hemoglobin 10.2 g/dL", "Fasting Blood Sugar 118 mg/dL",
                "CRP 42 mg/L", "Free T4 0.6 ng/dL",
                "Direct Bilirubin 0.9 mg/dL", "BP 138/88 mmHg"]


def test_kb_expanded_60_plus():
    assert len(PARAMS) >= 60, len(PARAMS)
    for pid in ("crp", "ft4", "direct_bilirubin", "bmi", "uacr", "mch"):
        assert pid in PARAMS


def test_new_params_parse_without_collision():
    v = parse_report_text("\n".join(REPORT_LINES))
    assert v["crp"] == 42 and v["ft4"] == 0.6
    assert v["direct_bilirubin"] == 0.9 and "bilirubin" not in v  # same line
    assert v["hb"] == 10.2 and v["bp_sys"] == 138


def test_pdf_pure_python_fallback():
    pdf = make_pdf(REPORT_LINES)
    text = _pdf_text_pure_python(pdf)
    assert "Hemoglobin 10.2" in text and "CRP 42" in text
    vals = parse_report_text(text)
    assert vals["hb"] == 10.2 and vals["fbs"] == 118


def test_pdf_upload_end_to_end():
    r = extract_upload(make_pdf(REPORT_LINES), "report.pdf")
    assert r["ok"] and r["kind"] == "pdf"
    assert r["method"] in ("pdftotext", "pure_python")
    assert r["needs_user_confirmation"] is True
    assert "confirm" in r["note"].lower()
    if shutil.which("pdftotext"):
        assert r["method"] == "pdftotext"


def test_pdf_octal_escapes_not_read_as_values():
    # Real lab PDFs encode ( ) * , - . as octal escapes \050 \051 \052
    # \054 \055 \056. Undecoded, the parser read 50/51/52/54/55/56 as
    # results (RBC 52, Creatinine 52, Cholesterol 55, Vitamin D 54...).
    lines = [r"Red blood Cells\052 5.1 million/uL",
             r"Urine Protein \050Albumin\051\052 Nil",
             r"Haematocrit \050HCT\051 44.2 %",
             r"Cholesterol\055Total\052 182 mg/dL",
             r"Creatinine\052 0.9 mg/dL",
             r"Uric acid is a chemical created when the body breaks "
             r"down substances called purines\056",
             r"Vitamin D is essential for strong\054 healthy bones\056",
             r"Vitamin D \05025-OH\051 18 ng/mL",
             r"Platelet Count \050PLT\051 2.5 lakh/uL",
             r"RDW\055CV 13.1 %",
             r"TSH is synthesized in response to FT3 \050free",
             r"TSH 2.4 uIU/mL"]
    text = _pdf_text_pure_python(make_pdf(lines))
    assert "\\0" not in text, text
    assert "Urine Protein (Albumin)*" in text
    vals = parse_report_text(text)
    assert vals["rbc"] == 5.1, vals
    assert vals["hct"] == 44.2, vals
    assert vals["chol"] == 182, vals
    assert vals["creatinine"] == 0.9, vals
    assert vals["vitd"] == 18, vals
    assert vals["platelets"] == 2.5, vals
    assert vals["rdw"] == 13.1, vals
    assert vals["tsh"] == 2.4, vals  # not 3 from "FT3"
    for pid in ("urine_protein_spot", "uric"):
        assert vals.get(pid) not in (50, 51, 52, 54, 55, 56), vals
    assert 50 not in vals.values() and 52 not in vals.values(), vals


def test_pasted_octal_escapes_not_read_as_values():
    # Defence in depth: even if escaped text reaches the parser
    # (paste / another extractor), escape digits are never results.
    vals = parse_report_text(
        "Creatinine\\052 0.9 mg/dL\n"
        "Urine Glucose \\050sugar\\051\\052 Nil\n"
        "SGOT\\052 28 U/L")
    assert vals["creatinine"] == 0.9 and vals["ast"] == 28, vals
    assert vals.get("urine_glucose") not in (50, 51, 52), vals


def test_column_layout_name_value_range_unit_lines():
    # Pure-Python PDF extraction (live server, no pdftotext) yields
    # name / value / range / unit on separate lines.
    vals = parse_report_text("\n".join([
        "Haemoglobin", "13.8", "13-17", "g/dL",
        "RBC Count", "4.92", "4.5 - 5.5", "10", "12", "/L",
        "Platelet Count (PLT)", "169", "150 - 410", "10", "9", "/L",
        "Total WBC Count", "5700", "4000 to 10000", "10", "9", "/L",
        "Absolute Lymphocyte Count", "1.60", "1.0-3.0", "10", "9", "/L",
        "Creatinine", "0.68", "0.5 - 1.2", "mg/dL"]))
    assert vals["hb"] == 13.8 and vals["rbc"] == 4.92, vals
    assert vals["platelets"] == 1.69, vals      # 169 x10^9/L in lakh/uL
    assert vals["wbc"] == 5700, vals            # plain count, not scaled
    assert vals["alc"] == 1600, vals            # 1.60 x10^9/L in /uL
    assert vals["creatinine"] == 0.68, vals


def test_flattened_superscript_unit_after_range():
    # pdftotext layout: unit after the range, superscript flattened.
    vals = parse_report_text(
        "Platelet Count (PLT)   169   150 - 410   109/L\n"
        "RBC Count   4.92   4.5 - 5.5   1012/L\n"
        "Total WBC Count   5700   4000 to 10000   109/L")
    assert vals["platelets"] == 1.69 and vals["rbc"] == 4.92, vals
    assert vals["wbc"] == 5700, vals


def test_image_ocr_fallback_is_graceful():
    png_1x1 = bytes.fromhex(
        "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
        "1f15c4890000000a49444154789c6360000000020001e221bc33000000"
        "0049454e44ae426082")
    r = extract_upload(png_1x1, "report.png")
    assert r["kind"] == "image" and r["needs_user_confirmation"] is True
    if ocr_available():
        assert r["method"] in ("tesseract", "rapidocr")
    else:
        assert r["method"] == "ocr_unavailable" and r["warning"]
        assert "paste" in r["warning"]


def test_upload_rejects_unknown_and_oversize():
    assert extract_upload(b"hello", "x.txt")["ok"] is False
    assert extract_upload(b"", "x.pdf")["ok"] is False


def test_prescription_purpose_timing_no_dose():
    d = explain_prescription(
        "Tab Dolo 650 1-0-1 khane ke baad\n"
        "Tab Pantocid 40 OD subah\n"
        "Tab Telma 40 OD\n"
        "Tab Azithral 500 OD")
    names = [m["medicine"] for m in d["medicines"]]
    assert names == ["Paracetamol", "Pantoprazole", "Telmisartan",
                     "Azithromycin"], names
    blob = json.dumps(d)
    for dose in ("650", "500"):
        assert dose not in blob, "dose must never be echoed"
    dolo = d["medicines"][0]
    assert any("1-0-1" in c for c in dolo["timing_codes_on_prescription"])
    assert "diagnosis" not in blob.lower() or "not a prescription" in blob
    assert "doctor" in d["disclaimer"]


def test_prescription_unknown_is_honest():
    d = explain_prescription("Tab Xyzabc 10 BD")
    assert d["count"] == 0 and "confirm" in d["note"]


def test_missing_values_and_printed_ranges_same_line():
    # Real Indian lab layout (pdftotext): plural absolute counts,
    # Glucose (F) heading + Fasting row, urine reaction/specific
    # gravity, microscopy intervals, printed ranges on every line.
    from engine import parse_report_details, analyze
    d = parse_report_details("\n".join([
        "Absolute Neutrophils Count 3.53 2.0-7.0 109/L",
        "Absolute Eosinophils Count 0.17 0.02-0.5 109/L",
        "Absolute Basophil Count 0 L 0.02-0.10 109/L",
        "Glucose (F)",
        "Fasting 78.8 60 - 100 mg/dl",
        "Creatinine* 0.68 0.67 - 1.30 mg/dL",
        "SGPT 22.7 <50 U/L",
        "Cholesterol-Total* 158 Desirable: <= 200 mg/dL",
        "Vitamin D 30.6 Deficiency <20 ng/ml",
        "Insufficiency 20-30 ng/mL",
        "Sufficiency 30-100 ng/mL",
        "Reaction (pH)* 6.0 4.5 - 8",
        "Specific Gravity* 1.020 1.010 - 1.030",
        "Pus Cells (WBCs)* 2-3 0-5 /hpf",
        "Epithelial Cells* 1-2 0-4 /hpf",
        "Platelet Count (PLT) 169 150 - 410 109/L",
        "Total WBC Count 5700 4000 to 10000 109/L"]))
    v, r = d["values"], d["ranges"]
    assert v["anc"] == 3530 and r["anc"] == {"ref_low": 2000, "ref_high": 7000}, d
    assert v["aec"] == 170 and r["aec"] == {"ref_low": 20, "ref_high": 500}, d
    assert v["abs_basophil"] == 0 and r["abs_basophil"] == {"ref_low": 20, "ref_high": 100}, d
    assert v["fbs"] == 78.8 and r["fbs"] == {"ref_low": 60, "ref_high": 100}, d
    assert v["urine_ph"] == 6.0 and r["urine_ph"] == {"ref_low": 4.5, "ref_high": 8}, d
    assert v["urine_sg"] == 1.02 and r["urine_sg"] == {"ref_low": 1.01, "ref_high": 1.03}, d
    # Microscopy interval -> midpoint, source line keeps "2-3".
    assert v["urine_pus"] == 2.5 and r["urine_pus"] == {"ref_low": 0, "ref_high": 5}, d
    assert v["urine_epithelial"] == 1.5 and r["urine_epithelial"] == {"ref_low": 0, "ref_high": 4}, d
    assert "2-3" in d["sources"]["urine_pus"]
    # Printed range converted with the value; plain WBC count not scaled.
    assert v["platelets"] == 1.69 and r["platelets"] == {"ref_low": 1.5, "ref_high": 4.1}, d
    assert v["wbc"] == 5700 and r["wbc"] == {"ref_low": 4000, "ref_high": 10000}, d
    # One-sided and labelled bands: deficiency band is never the range.
    assert r["alt"] == {"ref_low": None, "ref_high": 50}, d
    assert r["chol"] == {"ref_low": None, "ref_high": 200}, d
    assert r["vitd"] == {"ref_low": 30, "ref_high": 100}, d
    # Printed range priority end to end: creatinine 0.68 is inside
    # the printed 0.67-1.30 (normal), not borderline vs KB 0.7-1.3.
    payload = {pid: ({"value": val, **r[pid]} if pid in r else val)
               for pid, val in v.items()}
    cards = {c["id"]: c for c in analyze(payload, age=21, sex="male")["cards"]}
    assert cards["creatinine"]["status"] == "normal", cards["creatinine"]
    assert cards["creatinine"]["range_profile"] == "printed"
    assert cards["alt"]["status"] == "normal" and cards["alt"]["ref_high"] == 50
    assert cards["fbs"]["status"] == "normal"
    # Outside printed but inside typical range: low, but borderline.
    assert cards["abs_basophil"]["status"] == "low"
    assert cards["abs_basophil"]["severity"] == "borderline"


def test_missing_values_and_printed_ranges_column_layout():
    # Pure-Python PDF extraction (live server): name / value / range /
    # unit on separate lines, split one-sided limits and bands.
    from engine import parse_report_details
    d = parse_report_details("\n".join([
        "Absolute Neutrophils Count", "3.53", "2.0-7.0", "10", "9", "/L",
        "Absolute Basophil Count", "0", "L", "0.02-0.10", "10", "9", "/L",
        "Glucose (F)", "Fasting", "78.8", "60 - 100", "mg/dl",
        "Creatinine*", "0.68", "0.67 - 1.30", "mg/dL",
        "SGPT", "22.7", "<", "50", "U/L",
        "Cholesterol-Total*", "158", "Desirable: <", "= 200",
        "Borderline High: 201-239", "High: > 239", "mg/dL",
        "Vitamin D", "30.6", "Deficiency <", "20 ng/ml",
        "Insufficiency 20-30 ng/mL", "Sufficiency 30-100 ng/mL",
        "Toxicity > 100 ng/mL", "ng/ml",
        "Reaction (pH)*", "6.0", "4.5 - 8",
        "Specific Gravity*", "1.020", "1.010 - 1.030",
        "Pus Cells (WBCs)*", "2-3", "0 - 5", "/hpf",
        "Epithelial Cells*", "1-2", "0 - 4", "/hpf"]))
    v, r = d["values"], d["ranges"]
    assert v["anc"] == 3530 and r["anc"]["ref_high"] == 7000, d
    assert v["abs_basophil"] == 0 and r["abs_basophil"]["ref_low"] == 20, d
    assert v["fbs"] == 78.8 and r["fbs"] == {"ref_low": 60, "ref_high": 100}, d
    assert v["creatinine"] == 0.68 and r["creatinine"]["ref_low"] == 0.67, d
    assert v["alt"] == 22.7 and r["alt"] == {"ref_low": None, "ref_high": 50}, d
    assert v["chol"] == 158 and r["chol"] == {"ref_low": None, "ref_high": 200}, d
    assert v["vitd"] == 30.6 and r["vitd"] == {"ref_low": 30, "ref_high": 100}, d
    assert v["urine_ph"] == 6.0 and v["urine_sg"] == 1.02, d
    assert v["urine_pus"] == 2.5 and v["urine_epithelial"] == 1.5, d


def test_printed_range_bracket_and_unit_conversion():
    from engine import parse_report_details
    d = parse_report_details(
        "Haemoglobin (13.0 - 17.0) 12.5 g/dL\n"
        "Fasting Blood Sugar 5.5 3.9 - 5.5 mmol/L\n"
        "TSH 2.4 uIU/mL (0.35 - 5.5)")
    assert d["values"]["hb"] == 12.5
    assert d["ranges"]["hb"] == {"ref_low": 13.0, "ref_high": 17.0}, d
    # Range converted with the same factor as the value.
    assert abs(d["values"]["fbs"] - 99.088) < 0.01, d
    assert abs(d["ranges"]["fbs"]["ref_low"] - 70.2624) < 0.01, d
    assert d["ranges"]["tsh"] == {"ref_low": 0.35, "ref_high": 5.5}, d

if __name__ == "__main__":
    for n, f in sorted(globals().items()):
        if n.startswith("test_"):
            f(); print("ok", n)
    print("ALL PASS")
