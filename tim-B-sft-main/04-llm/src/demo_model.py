from __future__ import annotations

import json
import re
import time


class DummyModel:
    """Deterministic stand-in: quotes the first 25 words of retrieved evidence. Not a decision."""

    loaded = True
    name = "dummy-deterministic"
    BLOCK = re.compile(r"\[([^\]]+)\] role=(\w+)[^\n]*\n(.{40,}?)(?=\n\[[^\]\n]+\] role=|\n\n|\Z)", re.S)

    def _blocks(self, user: str) -> list[tuple[str, str, str]]:
        return [(eid, role, " ".join(text.split()[:25])) for eid, role, text in self.BLOCK.findall(user)]

    def generate(self, system: str, user: str, prefill: str = "{") -> tuple[str, int]:
        blocks = self._blocks(user)
        query = re.search(r"QUERY ([A-Z0-9.\-]+)", user)
        if query:
            qid = query.group(1)
            status = "MATCH" if qid in ("C01-Q2", "KAT-K1") and blocks else "NO_MATCH"
            cites = [{"evidence_id": blocks[0][0], "quote": blocks[0][2]}] if status == "MATCH" else []
            return json.dumps({"query_id": qid, "criterion_id": qid, "status": status,
                               "reason": "Dummy deterministik, bukan keputusan.", "citations": cites,
                               "confidence": 0.91}), 100
        criterion = re.search(r"CRITERION ([A-Z0-9.]+)", user).group(1)
        channels = re.search(r"REQUIRED OBJECT CHANNELS: (\[.*?\])", user).group(1)
        needed = re.findall(r"'(\w+)'", channels)
        picked = []
        for role in needed:
            hit = next((b for b in blocks if b[1] == role), None)
            if hit:
                picked.append({"evidence_id": hit[0], "quote": hit[2]})
        status = "PASS" if needed and len(picked) == len(needed) else "INSUFFICIENT_EVIDENCE"
        case = re.search(r'"case_id": "([^"]+)"', user)
        return json.dumps({"case_id": case.group(1) if case else criterion,
                           "criterion_id": criterion, "status": status,
                           "analysis": "Dummy deterministik atas evidence nyata.",
                           "reason": "Dummy, bukan keputusan substantif.", "recommendation": "",
                           "evidence_ids": [p["evidence_id"] for p in picked], "quotes": picked,
                           "confidence": 0.91}), 100


class RecordingModel:
    """Wrap any model and log latency, prompt tokens and raw output per call."""

    def __init__(self, model, name: str, verbose: bool = False):
        self.model = model
        self.name = name
        self.verbose = verbose
        self.calls: list[dict] = []

    @property
    def loaded(self) -> bool:
        return bool(self.model.loaded)

    def generate(self, system: str, user: str, prefill: str = "{") -> tuple[str, int]:
        label = re.search(r"(?:QUERY|CRITERION) ([A-Z0-9.\-]+)", user)
        started = time.perf_counter()
        text, prompt_tokens = self.model.generate(system, user, prefill)
        self.calls.append({
            "item": label.group(1) if label else "",
            "retry": "VALIDATOR FEEDBACK" in user,
            "latency_s": round(time.perf_counter() - started, 3),
            "prompt_tokens": int(prompt_tokens),
            "raw_output": text,
        })
        if self.verbose:
            last = self.calls[-1]
            print(f"  call {len(self.calls):2} {last['item']:8} retry={last['retry']!s:5} "
                  f"{last['latency_s']:6.1f}s prompt_tokens={last['prompt_tokens']}", flush=True)
        return text, prompt_tokens

    def summary(self) -> dict:
        latencies = [c["latency_s"] for c in self.calls]
        return {
            "model": self.name,
            "calls": len(self.calls),
            "retries": sum(c["retry"] for c in self.calls),
            "latency_total_s": round(sum(latencies), 2),
            "latency_mean_s": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
            "prompt_tokens_total": sum(c["prompt_tokens"] for c in self.calls),
        }
