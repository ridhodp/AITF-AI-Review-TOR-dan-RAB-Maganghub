#!/usr/bin/env python3
"""Ubah output tim retrieval menjadi input per pertanyaan Screening 1.

    python3 04-llm/src/retrieval_adapter.py FOLDER_JSON --tor-sections tor_full.json --output hasil.json

Masking belum dilakukan di sini, jadi hasilnya bertanda masked=false dan belum boleh masuk LLM.
Bila section yang diperlukan tidak ditemukan, pertanyaan ditandai EVIDENCE_NOT_RETRIEVED supaya tidak
disimpulkan NOT_PASS hanya karena retrieval melewatkannya.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

try:
    from tor_experiment import B1, OVERRIDE_QUERY, RUBRIC, S1_QUESTIONS, S2_ITEMS, clean_evidence_text
except ImportError:  # dipakai sebagai bagian paket src
    from src.tor_experiment import B1, OVERRIDE_QUERY, RUBRIC, S1_QUESTIONS, S2_ITEMS, clean_evidence_text

SCHEMA = "aitf.screening1-input.v1"
MIN_REFERENCE_SCORE = 0.1
MAX_REFERENCES = 5
MAX_TOR_CHARS = 12000
USES_REFERENCE = {"GEN-II.A.1", *S2_ITEMS}  # 5W+1H dan risiko dinilai dari rubrik, acuan retrieval tidak dipakai
SOURCE_TO_QUESTION = {"II.A.1": "GEN-II.A.1", "II.B.2": "GEN-II.B.2"}
# Setiap kelompok harus terwakili. Bagian lain dari ALLOWED boleh tetap ikut.
REQUIRED_SECTIONS = {
    "GEN-II.A.1": ["dasar hukum", "gambaran umum|latar belakang"],
    f"{B1}-WHAT": ["gambaran umum|latar belakang"],
    f"{B1}-WHY": ["gambaran umum|latar belakang"],
    f"{B1}-WHO": ["penerima manfaat"],
    f"{B1}-WHEN": ["timeline|workplan|tahapan dan waktu|kurun waktu"],
    f"{B1}-WHERE": ["metode pelaksanaan|lokasi|coverage|ruang lingkup"],
    f"{B1}-HOW": ["metode pelaksanaan|tahapan|strategi"],
    "GEN-II.B.2": ["manajemen ris"],
}
ALLOWED_EXTRA = {"GEN-II.A.1": "kerangka acuan|sampul", f"{B1}-WHEN": "metode pelaksanaan|strategi"}
NEW_SECTION = re.compile(r"^(?:[A-Z]|[IVX]+)\.\s")


def question_id(source_query_id):
    if source_query_id in S2_ITEMS:
        return source_query_id
    if source_query_id.startswith("II.B.1-"):
        return f"{B1}-{source_query_id.rsplit('-', 1)[1]}"
    return SOURCE_TO_QUESTION.get(source_query_id[:6])


def _matches(pattern, title):
    return bool(pattern and re.search(pattern, str(title), re.IGNORECASE))


def load_sources(folder):
    """Dokumen, hasil per pertanyaan, dan masalah format. Satu file rusak tidak menghentikan file lain."""
    sources, issues, documents = {}, [], set()
    for path in sorted(Path(folder).glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            documents.add(data["tor"])
            for result in data["hasil_per_chunk_tor"]:
                question = question_id(result["query_id"])
                # Pilihan LLM sudah dinilai relevan, jadi judul section tidak disaring lagi.
                result["curated"] = data.get("pengaturan", {}).get("pencarian", {}).get("mode") in ("llm_curated", "section_map")
                if question is None:
                    issues.append({"code": "UNKNOWN_QUERY", "file": path.name, "query_id": result["query_id"]})
                else:
                    sources.setdefault(question, []).append(result)
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            issues.append({"code": "INVALID_FILE", "file": path.name, "detail": f"{type(exc).__name__}: {exc}"})
    if len(documents) > 1:
        raise ValueError(f"Folder berisi lebih dari satu TOR: {sorted(documents)}")
    return (next(iter(documents)) if documents else None), sources, issues


def _recover_section(sections, pattern):
    """Ambil bab yang cocok beserta pecahan tabel sesudahnya, sampai judul huruf berikutnya."""
    for index, section in enumerate(sections or []):
        if _matches(pattern, section.get("bagian")):
            found = [section]
            for following in sections[index + 1:]:
                if NEW_SECTION.match(str(following.get("bagian", ""))):
                    break
                found.append(following)
            return {"judul": section["bagian"], "pages": sorted({p for s in found for p in s.get("halaman", [])}),
                    "text": "\n".join(s["teks"] for s in found)}
    return None


def build_case(review_id, question, results, sections=None):
    issues = []
    required, extra = REQUIRED_SECTIONS.get(question, []), ALLOWED_EXTRA.get(question)
    tor, seen, references = [], set(), {}
    for result in results:
        section = result.get("section") or {}
        title = section.get("judul", "")
        keep = result.get("curated") or not required
        if not keep and not any(_matches(p, title) for p in required) and not _matches(extra, title):
            issues.append({"code": "SECTION_MISMATCH", "section": title})
            continue
        for chunk in result.get("chunk_tor") or []:
            raw = str(chunk.get("text", ""))
            text = clean_evidence_text(raw)
            if text != raw.strip():
                issues.append({"code": "FOOTER_REMOVED", "section": title})
            if text and text not in seen:
                seen.add(text)
                tor.append({"source": title, "pages": [], "text": text, "provenance": "RETRIEVAL"})
            for hit in chunk.get("top_k") or []:
                key = re.sub(r"\s+", " ", str(hit.get("text", ""))).strip()
                if key and (key not in references or hit.get("skor", 0) > references[key].get("skor", 0)):
                    references[key] = hit
    present = {t["source"] for t in tor}
    missing = [p for p in required if not any(_matches(p, title) for title in present)]
    for pattern in missing[:]:
        recovered = _recover_section(sections, pattern)
        if recovered:
            text = clean_evidence_text(recovered["text"])
            if text and text not in seen:
                seen.add(text)
                tor.append({"source": recovered["judul"], "pages": recovered["pages"], "text": text,
                            "provenance": "TOR_SECTION_FALLBACK"})
            issues.append({"code": "SECTION_RECOVERED", "section": recovered["judul"]})
            missing.remove(pattern)
    for pattern in missing:
        issues.append({"code": "REQUIRED_SECTION_MISSING", "section": pattern})

    selected = []
    if question in USES_REFERENCE:
        ranked = sorted(references.values(), key=lambda h: -h.get("skor", 0))
        selected = [h for h in ranked if h.get("skor", 0) >= MIN_REFERENCE_SCORE][:MAX_REFERENCES]
        if not selected:
            issues.append({"code": "NO_RELEVANT_REFERENCE"})
    elif references:
        issues.append({"code": "REFERENCES_NOT_USED", "count": len(references)})
    if sum(len(t["text"]) for t in tor) > MAX_TOR_CHARS:
        issues.append({"code": "TOR_EVIDENCE_LONG"})

    evidence = [{"evidence_id": f"TOR{i}", "role": "TOR", "source": t["source"] or "Tanpa judul", "pages": t["pages"],
                 "text": t["text"], "provenance": t["provenance"]} for i, t in enumerate(tor, 1)]
    evidence += [{"evidence_id": f"REF{i}", "role": "REFERENCE", "source": str(h.get("dokumen", "Acuan")),
                  "pages": [], "text": h["text"], "provenance": "RETRIEVAL"} for i, h in enumerate(selected, 1)]
    if not tor or (question == "GEN-II.B.2" and missing):
        status = "EVIDENCE_NOT_RETRIEVED"
    elif missing or any(i["code"] == "SECTION_RECOVERED" for i in issues):
        status = "PARTIAL"
    else:
        status = "OK"
    source_question = results[0].get("query", question) if results else question
    return {"schema_version": SCHEMA if question not in S2_ITEMS else "aitf.screening2-input.v1", "review_id": review_id,
            "criterion": {"id": question, "question": OVERRIDE_QUERY.get(question, source_question), "rubric": RUBRIC[question],
                          "required_roles": ["TOR", "REFERENCE"] if question in USES_REFERENCE else ["TOR"]},
            "evidence": evidence,
            "metadata": {"evidence_status": status, "issues": issues, "masked": False, "ready_for_llm": False}}


def adapt(folder, sections=None):
    document, sources, file_issues = load_sources(folder)
    review_id = str(document).split()[0] if document else None
    cases = [build_case(review_id, q, sources.get(q, []), sections) for q in (*S1_QUESTIONS, *S2_ITEMS)]
    for case in cases:
        if case["criterion"]["id"] not in sources:
            case["metadata"]["issues"].append({"code": "QUESTION_NOT_IN_RETRIEVAL"})
    return {"review_id": review_id, "file_issues": file_issues, "cases": cases,
            "summary": {"evidence_status": dict(Counter(c["metadata"]["evidence_status"] for c in cases)),
                        "issues": dict(Counter(i["code"] for c in cases for i in c["metadata"]["issues"]))}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("--tor-sections", help="tor_full.json untuk memulihkan section yang tidak terambil")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    sections = None
    if args.tor_sections:
        sections = json.loads(Path(args.tor_sections).read_text(encoding="utf-8"))[0]["bab"]
    result = adapt(args.folder, sections)
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(result["summary"], ensure_ascii=False, indent=1))
