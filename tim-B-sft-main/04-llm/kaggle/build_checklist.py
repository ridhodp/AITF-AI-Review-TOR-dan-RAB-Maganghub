#!/usr/bin/env python3
"""Extract the authoritative checklist into a JSON contract for the Kaggle demo."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECKLIST = ROOT / "01-source-data" / "checklist" / "Checklist Reviu Analisis (1).xlsx"
# Chunking team's query sheet: only the "Query" column is used (retrieval input).
# Evidence/Answer columns are ground truth and never enter the checklist.
GT_QUERIES = ROOT / "04-llm" / "data" / "gt" / "gt-query.csv"

def load_gt_queries() -> dict[str, str]:
    import csv

    if not GT_QUERIES.exists():
        return {}
    with GT_QUERIES.open(encoding="utf-8") as handle:
        return {row["Index"].strip(): row["Query"].strip() for row in csv.DictReader(handle) if row.get("Query")}

# Tim LLM scope for Screening 1: section II.A, II.C, and section IV in full.
S1_SCOPE = ["II.A.1", "II.C.1", "II.C.2", "IV.A.1", "IV.B.1", "IV.C.1"]

S1_ROLES = {
    "II.A.1": ["TOR", "REFERENCE"],
    "II.C.1": ["TOR"],
    "II.C.2": ["TOR", "REFERENCE"],
    "IV.A.1": ["TOR", "RAB"],
    "IV.B.1": ["RAB", "REFERENCE"],
    "IV.C.1": ["RAB", "REFERENCE"],
}


def extract() -> dict:
    from openpyxl import load_workbook

    workbook = load_workbook(CHECKLIST, read_only=True, data_only=True)

    screening1 = []
    sheet = workbook["Screening satu"]
    for row in sheet.iter_rows(values_only=True):
        cells = [str(v).strip() if v is not None else "" for v in row]
        criterion_id = next((c for c in cells if re.fullmatch(r"(?:I|II|III|IV)\.[A-Z]\.\d+", c)), None)
        if not criterion_id or criterion_id not in S1_SCOPE:
            continue
        rubric = cells[4] if len(cells) > 4 else ""
        group_question = cells[2] if len(cells) > 2 else ""
        source = cells[5] if len(cells) > 5 else ""
        feedback = cells[6] if len(cells) > 6 else ""
        screening1.append({
            "criterion_id": criterion_id,
            "question": group_question or rubric,
            "rubric": rubric,
            "required_roles": S1_ROLES.get(criterion_id, ["TOR"]),
            "source": source,
            "feedback_if_failed": feedback,
        })

    gt_queries = load_gt_queries()
    screening2 = []
    sheet2 = workbook["Screening 2"]
    for row in sheet2.iter_rows(min_row=4, values_only=True):
        cells = [str(v).strip() if v is not None else "" for v in row]
        number = cells[0] if cells else ""
        if not re.fullmatch(r"\d+\.0", number):
            continue
        index = int(float(number))
        category = cells[3] if len(cells) > 3 else ""
        match = re.search(r"(\d)", category)
        screening2.append({
            "criterion_id": f"C{index:02d}-Q2",
            "query_id": f"C{index:02d}-Q2",
            "question": cells[1] if len(cells) > 1 else "",
            "rubric": cells[2] if len(cells) > 2 else "",
            "category": int(match.group(1)) if match else None,
            # Screening 2 judges the Rincian Output described in the TOR. Reference
            # documents support interpretation but are not a mandatory quote source.
            "required_roles": ["TOR"],
            "retrieval_query": gt_queries.get(f"C{index:02d}", ""),
        })

    return {
        "schema_version": "aitf.checklist.v1",
        "source_file": CHECKLIST.name,
        "screening1": screening1,
        "screening2": screening2,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    data = extract()
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "checklist.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"screening1={len(data['screening1'])} screening2={len(data['screening2'])}")
    for item in data["screening1"]:
        print(" ", item["criterion_id"], item["required_roles"])
    for item in data["screening2"]:
        print(" ", item["criterion_id"], "kategori", item["category"])


if __name__ == "__main__":
    main()
