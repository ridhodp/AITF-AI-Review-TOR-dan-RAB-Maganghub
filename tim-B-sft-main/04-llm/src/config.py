from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class LLMConfig:
    model_name: str = "Qwen/Qwen2.5-3B-Instruct"
    load_in_4bit: bool = True
    max_new_tokens: int = 1024
    do_sample: bool = False

    evidence_chars: int = 1200
    package_chars: int = 9000
    max_citations: int = 4

    max_retries: int = 1
    min_confidence: float = 0.6

    category_groups: dict[int, list[str]] = field(default_factory=lambda: {
        1: ["C01-Q2", "C02-Q2", "C03-Q2"],
        2: ["C04-Q2", "C05-Q2", "C06-Q2", "C07-Q2", "C08-Q2", "C09-Q2", "C10-Q2"],
        3: ["C11-Q2"],
        4: ["C12-Q2"],
    })

    screening1_criteria: list[str] = field(default_factory=lambda: [
        "II.A.1", "II.C.1", "II.C.2", "IV.A.1", "IV.B.1", "IV.C.1",
    ])
