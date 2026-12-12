"""Lint backend harus tetap bersih (task 23.2).

Menjalankan ``ruff check`` pada seluruh backend. Di-skip bila ruff tidak terpasang.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(shutil.which("ruff") is None, reason="ruff tidak terpasang")
def test_ruff_check_is_clean():
    result = subprocess.run(
        ["ruff", "check", ".", "--no-cache", "--output-format", "concise"],
        cwd=BACKEND, capture_output=True, text=True,
    )
    assert result.returncode == 0, "Temuan lint (perbaiki dengan `ruff check --fix`):\n" + result.stdout
