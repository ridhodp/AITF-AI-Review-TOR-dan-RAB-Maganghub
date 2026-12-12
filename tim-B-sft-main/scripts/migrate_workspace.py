#!/usr/bin/env python3
import argparse
from pathlib import Path


MOVES = [
    ("Kebutuhan Data UGM Batch 2/1. Checklist review", "01-source-data/checklist"),
    ("Kebutuhan Data UGM Batch 2/2. Dokumen pendukung (kepmen, dll)", "01-source-data/reference"),
    ("Kebutuhan Data UGM Batch 2/3. Template TOR dan RAB", "01-source-data/templates"),
    ("Kebutuhan Data UGM Batch 2/4. TOR yang dimasking", "01-source-data/tor/masked"),
    ("Kebutuhan Data UGM Batch 2/5. contoh TOR asli (5 TOR)", "01-source-data/tor/original"),
    ("Kebutuhan Data UGM Batch 2/6. color guide, button - contoh tampilan  dll", "01-source-data/supporting/ui-guide"),
    ("Kebutuhan Data UGM Batch 2/7. RAB yang dimasking", "01-source-data/rab/masked"),
    ("docs/llm-pipeline/catalogs/query-substansi.json", "03-retrieval/queries/query-substansi.json"),
    ("docs/llm-pipeline/catalogs/criterion-query-mapping.json", "03-retrieval/queries/criterion-query-mapping.json"),
    ("docs/llm-pipeline/catalogs/dokumen-acuan.json", "02-ingestion/dokumen-acuan.json"),
    ("docs/llm-pipeline/examples", "04-llm/contracts/examples"),
    ("docs/llm-pipeline/04-input-output-contract.md", "04-llm/contracts/README.md"),
    ("radish-pilot/notebook_v2", "04-llm/src/notebook_v2"),
    ("radish-pilot/build_notebook_v2.py", "04-llm/src/build_notebook_v2.py"),
    ("radish-pilot/AITF_End_to_End_Kaggle_v2.ipynb", "04-llm/notebooks/AITF_End_to_End_Kaggle_v2.ipynb"),
    ("radish-pilot/tests", "04-llm/tests"),
    ("radish-pilot/outputs/kaggle-v4", "04-llm/outputs/kaggle-v4"),
    ("backend", "05-backend/implementation"),
    ("docs/llm-pipeline", "06-docs/llm-pipeline"),
    ("docs/superpowers", "06-docs/design"),
    ("radish-pilot/AITF_End_to_End_Kaggle.ipynb", "archive/old-notebooks/AITF_End_to_End_Kaggle.ipynb"),
    ("radish-pilot/Radish_Pipeline_Kaggle.ipynb", "archive/old-notebooks/Radish_Pipeline_Kaggle.ipynb"),
    ("aitf_2.ipynb", "archive/old-notebooks/aitf_2.ipynb"),
    ("Screenshot 2026-09-10 at 11.37.33.png", "archive/screenshots/Screenshot 2026-09-10 at 11.37.33.png"),
    ("NDA_LAST-compressed.pdf", "archive/miscellaneous/NDA_LAST-compressed.pdf"),
    ("Matriks Tim - Reviu TOR.xlsx - Tim 1.csv", "archive/miscellaneous/Matriks Tim - Reviu TOR.xlsx - Tim 1.csv"),
    ("Matriks Tim - Reviu TOR.xlsx - Tim 2.csv", "archive/miscellaneous/Matriks Tim - Reviu TOR.xlsx - Tim 2.csv"),
]


def migrate(root: Path, apply: bool) -> None:
    for source_text, target_text in MOVES:
        source, target = root / source_text, root / target_text
        if not source.exists():
            print(f"SKIP missing: {source_text}")
            continue
        if target.exists():
            raise FileExistsError(f"Collision: {target}")
        print(f"MOVE {source_text} -> {target_text}")
        if apply:
            target.parent.mkdir(parents=True, exist_ok=True)
            source.rename(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    migrate(args.root.resolve(), args.apply)
