"""llm_config.json (EXP05) adalah satu-satunya sumber prompt Tim B: teksnya dipakai apa adanya oleh sistem."""
import importlib.util
from pathlib import Path

from app.core.config import Settings
from app.services.retrieval.config import CHECKLISTS_SCREENING1
from app.services.review import kategorisasi, llm_config
from app.services.review.prompt_profiles import PROFILES


def test_every_s1_checklist_entry_is_an_aspect_of_a_built_in_item():
    assert len(llm_config.S1_TEXTS) == len(llm_config.CONFIG["s1_checklist"]) == 8
    for code, aspect in llm_config.S1_TEXTS:
        assert aspect in CHECKLISTS_SCREENING1[code]["queries"]
    assert PROFILES["exp05"].texts == llm_config.S1_TEXTS


def test_the_system_prompts_and_the_non_traits_are_the_training_texts():
    assert PROFILES["exp05"].system == llm_config.CONFIG["system"]["S1"]
    assert kategorisasi.SYSTEM_PROMPT == llm_config.CONFIG["system"]["S2"]
    assert f"BUKAN CIRI: {kategorisasi.NOT_A_TRAIT}" in llm_config.CONFIG["s2_kategori"]


def test_the_categories_are_read_from_every_category_line():
    assert list(llm_config.S2_CATEGORIES) == ["K1", "K2", "K3", "K4"]
    assert [row["fallback"] for row in llm_config.S2_CATEGORIES.values()] == [False, False, False, True]


def test_the_default_settings_follow_generation():
    defaults = Settings.model_fields
    assert defaults["LLM_MAX_TOKENS"].default == llm_config.GENERATION["max_tokens"]
    assert defaults["LLM_TIMEOUT_SECONDS"].default == llm_config.GENERATION["timeout"]


def test_the_category_migration_copies_the_category_lines():
    path = Path(__file__).parents[1] / "migrations" / "versions" / "0021_category_llm_config_texts.py"
    spec = importlib.util.spec_from_file_location("migration_0021", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    assert migration.TEXTS == {code: (row["name"], row["trait"], row["example"]) for code, row in llm_config.S2_CATEGORIES.items()}
