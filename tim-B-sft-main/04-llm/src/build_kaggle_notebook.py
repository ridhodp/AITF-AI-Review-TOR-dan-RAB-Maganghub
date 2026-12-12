#!/usr/bin/env python3
"""Build a self-contained Kaggle notebook by inlining 04-llm/src modules."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent
SRC = ROOT
NOTEBOOK = PROJECT / "notebooks" / "demo_screening.ipynb"
OUTPUT = PROJECT / "notebooks" / "demo_screening_kaggle.ipynb"

MODULES = ["config.py", "schemas.py", "adapter.py", "prompts.py", "model.py", "screening.py", "envelope.py", "corpus.py"]
BOOTSTRAP = "from pathlib import Path as _P\n_TARGET = _P('/kaggle/working/04-llm/src')\n(_TARGET / 'notebook_v2').mkdir(parents=True, exist_ok=True)\n_FILES = {}\n"


def main() -> None:
    nb = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    files = {name: (SRC / name).read_text(encoding="utf-8") for name in MODULES}
    files["notebook_v2/core.py"] = (SRC / "notebook_v2" / "core.py").read_text(encoding="utf-8")

    lines = [BOOTSTRAP]
    for name, content in files.items():
        lines.append(f"_FILES[{name!r}] = {content!r}\n")
    lines.append("for _name, _content in _FILES.items():\n")
    lines.append("    _path = _TARGET / _name\n")
    lines.append("    _path.parent.mkdir(parents=True, exist_ok=True)\n")
    lines.append("    _path.write_text(_content, encoding='utf-8')\n")
    lines.append("(_TARGET / 'notebook_v2' / '__init__.py').write_text('', encoding='utf-8')\n")
    lines.append("(_TARGET / '__init__.py').write_text('', encoding='utf-8')\n")
    lines.append("print('modules:', len(_FILES))")

    bootstrap_cell = {
        "cell_type": "code",
        "execution_count": None,
        "id": "bootstrap-modules",
        "metadata": {},
        "outputs": [],
        "source": "".join(lines),
    }
    nb["cells"].insert(2, bootstrap_cell)
    for index, cell in enumerate(nb["cells"]):
        cell.setdefault("id", f"cell-{index:02d}")

    OUTPUT.write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")
    print(OUTPUT, len(nb["cells"]), "cells")


if __name__ == "__main__":
    main()
