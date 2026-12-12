"""Eksperimen Screening 1 dan 2 dari input berstruktur retrieval.

Modul ini hanya memakai pustaka standar. Model diberikan sebagai fungsi, sehingga logika bisa diuji
tanpa GPU. Notebook Colab menyalin isi modul ini apa adanya.
"""
from __future__ import annotations

import json
import math
import re
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path

EXPERIMENT = "topk_tor"
S1_ITEMS = ("GEN-II.A.1", "GEN-II.B.1", "GEN-II.B.2")
S2_ITEMS = ("KAT-K1", "KAT-K2", "KAT-K3")
B1 = "GEN-II.B.1"
B1_QUESTIONS = tuple(f"{B1}-{aspect}" for aspect in ("WHAT", "WHY", "WHO", "WHEN", "WHERE", "HOW"))
S1_QUESTIONS = ("GEN-II.A.1", *B1_QUESTIONS, "GEN-II.B.2")  # 8 pertanyaan, direduksi menjadi 3 output akhir
CATEGORY = {"KAT-K1": 1, "KAT-K2": 2, "KAT-K3": 3}
MAX_ISI_WORDS = 40
MONTHS = ("januari", "februari", "maret", "april", "mei", "juni", "juli", "agustus", "september", "oktober",
          "november", "desember")
NUMBER = re.compile(r"\d[\d.,]*\d|\d")
CLASSES = {"S1": ("PASS", "NOT_PASS"), "S2": ("MATCH", "NOT_MATCH")}
OVERRIDE_QUERY = {
    "GEN-II.A.1": "Apakah RO memiliki keterkaitan dengan PKPN, prioritas nasional, Renstra, serta arahan "
    "atau direktif Presiden (rapat terbatas, risalah sidang kabinet) dan arahan atau keputusan Menteri?",
    f"{B1}-WHAT": "Apakah TOR menjelaskan apa Rincian Output (RO) yang akan dihasilkan?",
    f"{B1}-WHY": "Apakah TOR menjelaskan mengapa RO perlu dilaksanakan?",
    f"{B1}-WHO": "Apakah TOR menjelaskan siapa penerima manfaat RO?",
    f"{B1}-WHEN": "Apakah TOR menjelaskan kapan RO dilaksanakan?",
    f"{B1}-WHERE": "Apakah TOR menjelaskan di mana RO dilaksanakan, atau RO memang tidak memerlukan lokasi fisik?",
    f"{B1}-HOW": "Apakah TOR menjelaskan bagaimana RO dilaksanakan?",
}
RUBRIC = {
    "GEN-II.A.1": "TOR, biasanya di Latar Belakang - Gambaran Umum, menunjukkan keterkaitan RO dengan PKPN, prioritas "
    "nasional, Renstra, direktif Presiden, atau direktif Menteri. RPJMN dan RKP bukan syarat penilaian.",
    f"{B1}-WHAT": "PASS bila cover atau Latar Belakang - Gambaran Umum menjelaskan apa yang dihasilkan RO.",
    f"{B1}-WHY": "PASS bila Latar Belakang - Dasar Hukum atau Gambaran Umum menjelaskan alasan atau kebutuhan RO.",
    f"{B1}-WHO": "PASS bila bagian Penerima Manfaat menyebut pihak yang menerima manfaat.",
    f"{B1}-WHEN": "PASS bila Strategi Pencapaian Keluaran (tahapan dan waktu pelaksanaan) atau Kurun Waktu Pencapaian Keluaran menyebut waktu.",
    f"{B1}-WHERE": "PASS bila Gambaran Umum atau Metode Pelaksanaan menyebut lokasi, atau RO memang tidak memerlukan lokasi fisik "
    "seperti penyusunan kebijakan atau dukungan manajemen dan alasan menyebut hal itu. NOT_PASS bila lokasi diperlukan tetapi tidak dijelaskan.",
    f"{B1}-HOW": "PASS bila Strategi Pencapaian Keluaran menjelaskan cara pelaksanaan.",
    "GEN-II.B.2": "TOR, umumnya di sub bab Manajemen Risiko, menjelaskan kejadian atau faktor risiko beserta strategi mitigasinya.",
    "KAT-K1": "MATCH hanya bila TOR menunjukkan RO wajib dan mengikat: arahan atau prioritas Presiden, belanja "
    "operasional dasar, layanan inti PNBP, layanan publik esensial, atau Operational Maintenance.",
    "KAT-K2": "MATCH hanya bila TOR menunjukkan prioritas Menteri yang ditetapkan resmi, pengembangan layanan publik "
    "esensial, pendukung PNBP, kontrak tahun jamak, atau amanat Inpres atau Perpres yang khusus untuk RO ini.",
    "KAT-K3": "MATCH hanya bila TOR menunjukkan dukungan tidak langsung pada prioritas Presiden, keterkaitan dengan "
    "Renstra, atau layanan dukungan manajemen.",
}
# Prompt v8: bukti berupa ringkasan isi evidence, bukan kutipan persis. Riwayat: 06-docs/llm-pipeline/12-riwayat-prompt.md
BUKTI_RULES = """bukti: 1-3 temuan {"evidence_id":"TOR1","bagian":"judul bagian evidence","isi":"ringkasan isi evidence yang relevan"}.
Angka, tanggal, bulan, dan tahun di isi harus sama dengan evidence. Jangan menambahkan informasi yang tidak ada di evidence."""
SYSTEM_S1 = """Anda asisten reviu TOR pemerintah. Nilai satu kriteria hanya berdasarkan evidence.
Jawab satu objek JSON berbahasa Indonesia tanpa teks lain, dengan urutan kunci bukti, reasoning, status, recommendation.
""" + BUKTI_RULES + """
Bila tidak ada bukti yang memenuhi rubrik, isi bukti dengan bagian yang kurang atau [], lalu jelaskan di reasoning.
reasoning: hubungkan bukti dengan rubrik. Jelaskan isi TOR, bukan proses penilaian.
status: PASS atau NOT_PASS. Teks yang hanya berkaitan secara umum belum memenuhi kriteria. PASS wajib punya bukti TOR.
recommendation: perbaikan konkret untuk TOR ini dan bagian yang perlu ditambah atau diubah. Bila PASS, isi "-".
Bentuk jawaban: {"bukti":[...],"reasoning":"...","status":"PASS atau NOT_PASS","recommendation":"..."}"""
REFERENCE_RULE = """
Evidence REF adalah acuan. Bila isi TOR bertentangan dengan acuan, tulis bukti dari TOR dan REF, jelaskan pertentangannya di reasoning, dan beri status NOT_PASS."""
SYSTEM_S2 = """Anda asisten kategorisasi Rincian Output. Nilai satu kategori hanya berdasarkan evidence.
Evidence REF adalah definisi kategori. Evidence TOR adalah bukti tentang RO.
Jawab satu objek JSON berbahasa Indonesia tanpa teks lain, dengan urutan kunci bukti, reasoning, status, recommendation.
""" + BUKTI_RULES + """
bukti hanya boleh dari evidence TOR. Pada NOT_MATCH, bukti boleh [].
reasoning: jelaskan ciri kategori yang ada atau tidak ada di TOR.
status: MATCH atau NOT_MATCH. Jawab NOT_MATCH bila TOR tidak menyebut secara jelas ciri kategori yang ditanyakan.
Manfaat umum, gambaran umum, tabel risiko, dan daftar peraturan umum belum cukup untuk MATCH. MATCH wajib punya bukti TOR.
recommendation: isi "-".
Bentuk jawaban: {"bukti":[...],"reasoning":"...","status":"MATCH atau NOT_MATCH","recommendation":"-"}"""
# Footer tanda tangan elektronik bisa muncul utuh di tengah teks, atau terpotong di batas chunk.
FOOTER_PATTERNS = (
    r"Catatan\s*:?\s*-?\s*UU\s*ITE.*?diterbitkan\s+(?:\S+/)?BSrE(?:\s*\[MASKED DATA\])*",
    r"Catatan\s*:?\s*-?\s*UU\s*ITE.*?(?:alat\s+bukti\s+hukum\s+yang\s+sah\.?\"?|$)",
    r"(?:Informasi\s+)?Elektronik\s+dan/atau\s+Dokumen\s+Elektronik.*?alat\s+bukti\s+hukum\s+yang\s+sah\.?\"?",
    r"-?\s*(?:Dokumen\s+ini\s+telah\s+)?ditandatangani\s+secara\s+elektronik\s+menggunakan\s+sertifikat\s+elektronik"
    r"\s+yang\s+diterbitkan\s+(?:\S+/)?BSrE(?:\s*\[MASKED DATA\])*",
)


class InputTooLong(Exception):
    """Prompt melewati batas token. Prompt tidak dipotong karena bukti bisa hilang tanpa terlihat."""

    def __init__(self, input_tokens, limit):
        super().__init__(f"Prompt {input_tokens} token melewati batas {limit}")
        self.input_tokens = input_tokens


def is_s1(item):
    return item.startswith("GEN-")


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_labels(data_dir):
    labels = {}
    for row in load_json(Path(data_dir, "labels.json")):
        status = row.get("final_status")
        labels[(row["review_id"], row["item"])] = "NOT_MATCH" if status == "NO_MATCH" else status
    return labels


def clean_evidence_text(text):
    for pattern in FOOTER_PATTERNS:
        text = re.sub(pattern, " ", text, flags=re.IGNORECASE | re.DOTALL)
    return re.sub(r"[ \t]{2,}", " ", text).strip()


def build_messages(base, item, question, evidence):
    system = SYSTEM_S1 if is_s1(item) else SYSTEM_S2
    if is_s1(item) and any(e["role"] == "REFERENCE" for e in evidence):
        system += REFERENCE_RULE
    blocks = [f"<evidence id=\"{e['evidence_id']}\" sumber=\"{e['source']}\">\n{e['text']}\n</evidence>" for e in evidence]
    user = (f"REVIEW {base}\n\nKRITERIA {item}: {question}\nRUBRIK: {RUBRIC[item]}\n\nEVIDENCE:\n\n"
            + "\n\n".join(blocks) + "\n\nJawab JSON saja.")
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def parse_json(text):
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        value = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def _compact(text):
    """Hasil ekstraksi sering memecah kata, misalnya "perubah an", jadi spasi tidak ikut dibandingkan."""
    return re.sub(r"\s+", "", str(text)).casefold()


def _numbers(text):
    text = str(text)
    found = NUMBER.findall(text) + NUMBER.findall(re.sub(r"\s+", "", text))  # hasil ekstraksi sering memecah angka
    return {re.sub(r"[.,]", "", n) for n in found}


def _months(text):
    return {m for m in MONTHS if re.search(rf"\b{m}\b", str(text).casefold())}


def _bukti_errors(item, bukti, by_id):
    """Bukti tidak harus kutipan persis, tetapi ID harus ada, bagian cocok, dan angka/bulan di isi harus ada di evidence."""
    if not isinstance(bukti, dict):
        return ["INVALID_BUKTI"]
    evidence = by_id.get(bukti.get("evidence_id"))
    if evidence is None:
        return ["UNKNOWN_EVIDENCE_ID"]
    errors, isi = [], str(bukti.get("isi") or "")
    if not is_s1(item) and evidence["role"] != "TOR":
        errors.append("WRONG_ROLE")
    if not isi.strip():
        errors.append("EMPTY_BUKTI")
    bagian, source = _compact(bukti.get("bagian") or ""), _compact(evidence.get("source") or "")
    if evidence["role"] == "TOR" and bagian and source and bagian not in source and source not in bagian:
        errors.append("BAGIAN_MISMATCH")
    if _numbers(isi) - _numbers(evidence["text"]) or _months(isi) - _months(evidence["text"]):
        errors.append("FACT_NOT_IN_EVIDENCE")
    return errors


def repair_answer(parsed, evidence):
    """Perbaikan mekanis yang tidak mengubah penilaian. Mengembalikan jumlah perbaikan."""
    if not isinstance(parsed, dict):
        return 0
    repairs = 0
    if "reasoning" not in parsed and "reason" in parsed:
        parsed["reasoning"] = parsed.pop("reason")
        repairs += 1
    bukti = parsed.get("bukti")
    if isinstance(bukti, list):
        ids = {e["evidence_id"] for e in evidence}
        for index, item in enumerate(bukti):
            if isinstance(item, str):
                try:
                    bukti[index] = json.loads(item)
                    repairs += 1
                except json.JSONDecodeError:
                    pass
        for item in bukti:
            if isinstance(item, dict) and item.get("evidence_id") not in ids and item.get("bagian"):
                hits = [e for e in evidence if _compact(e.get("source") or "") == _compact(item["bagian"])]
                if len(hits) == 1:
                    item["evidence_id"] = hits[0]["evidence_id"]
                    repairs += 1
    return repairs + _tidy_answer(parsed)


def _tidy_answer(parsed):
    """Rapikan bentuk jawaban tanpa mengubah status. Jawaban mentah tetap ada di raw_output."""
    changes = 0
    if parsed.get("status") in ("PASS", "MATCH") and parsed.get("recommendation", "-") != "-":
        parsed["recommendation"] = "-"
        changes += 1
    return changes


def verify(item, parsed, evidence):
    if parsed is None:
        return ["PARSE_FAILED"]
    by_id = {e["evidence_id"]: e for e in evidence}
    errors = []
    status = parsed.get("status")
    if not str(parsed.get("reasoning", "")).strip():
        errors.append("MISSING_REASONING")
    if status not in CLASSES["S1" if is_s1(item) else "S2"]:
        return errors + ["INVALID_STATUS"]
    bukti = parsed.get("bukti")
    if not isinstance(bukti, list):
        return errors + ["MISSING_BUKTI"]
    for b in bukti:
        errors += _bukti_errors(item, b, by_id)
    if status in ("PASS", "MATCH") and not any(isinstance(b, dict) and by_id.get(b.get("evidence_id"), {}).get("role") == "TOR"
                                               for b in bukti):
        errors.append("PASS_WITHOUT_BUKTI" if is_s1(item) else "MATCH_WITHOUT_BUKTI")
    if status == "NOT_PASS" and str(parsed.get("recommendation", "")).strip() in ("", "-"):
        errors.append("MISSING_RECOMMENDATION")
    return sorted(set(errors))


def long_bukti_count(parsed):
    """Isi bukti yang terlalu panjang tetap sah, hanya dicatat untuk dipantau."""
    if not isinstance(parsed, dict):
        return 0
    return sum(isinstance(b, dict) and len(str(b.get("isi") or "").split()) > MAX_ISI_WORDS for b in parsed.get("bukti") or [])


GENERAL_NOTES = {"MISSING_REASONING": "reasoning kosong.", "MISSING_BUKTI": "Kunci bukti tidak ada.",
                 "PASS_WITHOUT_BUKTI": "PASS harus punya bukti dari evidence TOR.",
                 "MATCH_WITHOUT_BUKTI": "MATCH harus punya bukti dari evidence TOR.",
                 "MISSING_RECOMMENDATION": "NOT_PASS harus punya recommendation yang konkret."}


def rejection_note(item, parsed, errors, evidence):
    """Catatan retry menyebut kesalahan spesifik tanpa menyertakan seluruh jawaban lama, supaya prompt tetap pendek."""
    if "PARSE_FAILED" in errors:
        return ("Jawaban sebelumnya bukan JSON lengkap, kemungkinan terlalu panjang. Jawab ulang dengan JSON lengkap "
                "dan paling banyak 3 bukti yang ringkas.")
    if "INVALID_STATUS" in errors:
        allowed = " atau ".join(CLASSES["S1" if is_s1(item) else "S2"])
        return f"Jawaban sebelumnya tidak memuat kunci status yang valid. Jawab ulang dengan JSON lengkap dengan \"status\" bernilai {allowed}."
    by_id = {e["evidence_id"]: e for e in evidence}
    lines = ["Jawaban sebelumnya belum dapat diterima."]
    lines += [GENERAL_NOTES[e] for e in errors if e in GENERAL_NOTES]
    bad = []
    if isinstance(parsed, dict):
        for b in parsed.get("bukti") or []:
            problems = _bukti_errors(item, b, by_id)
            if problems:
                eid, isi = (b.get("evidence_id"), b.get("isi")) if isinstance(b, dict) else (None, b)
                bad.append(f"- {eid} ({', '.join(problems)}): {str(isi)[:150]}")
    if bad:
        lines += ["Bukti yang harus diganti:", *bad]
    lines.append("Evidence yang tersedia: " + "; ".join(f"{k} = {v.get('source', '')}" for k, v in by_id.items()) + ". "
                 "Angka, tanggal, bulan, dan tahun di isi harus ada di evidence yang disebut.")
    status = parsed.get("status") if isinstance(parsed, dict) else None
    if status in CLASSES["S1" if is_s1(item) else "S2"]:
        lines.append(f"Status tetap {status}. Yang diperbaiki hanya bagian yang disebut di atas.")
    lines.append("Jawab ulang dengan JSON lengkap yang memuat bukti, reasoning, status, dan recommendation.")
    return "\n".join(lines)


def run_one(generate, base, item, messages, evidence, max_attempts=2):
    """generate(messages) -> dict berisi text, input_tokens, output_tokens, peak_vram_mb."""
    attempts = []
    final = None
    current = messages
    classes = CLASSES["S1" if is_s1(item) else "S2"]
    locked_status = None  # Retry hanya memperbaiki kutipan, status dari jawaban valid pertama tidak boleh berubah.
    for number in range(1, max_attempts + 1):
        started = time.perf_counter()
        try:
            out = generate(current)
            error = None
        except Exception as exc:  # kegagalan model dicatat, eksperimen tetap lanjut
            out = {"text": "", "input_tokens": getattr(exc, "input_tokens", None), "output_tokens": None,
                   "peak_vram_mb": None}
            error = f"{type(exc).__name__}: {str(exc)[:300]}"
            error_code = "INPUT_TOO_LONG" if isinstance(exc, InputTooLong) else "MODEL_ERROR"
        elapsed = time.perf_counter() - started
        parsed = parse_json(out["text"]) if error is None else None
        repairs = repair_answer(parsed, evidence)
        errors = [error_code] if error else verify(item, parsed, evidence)
        status = parsed.get("status") if isinstance(parsed, dict) else None
        if locked_status and status in classes and status != locked_status:
            errors = sorted({*errors, "STATUS_CHANGED"})
        elif status in classes:
            locked_status = status
        attempts.append({"attempt": number, "latency_s": round(elapsed, 3), "input_tokens": out["input_tokens"],
                         "output_tokens": out["output_tokens"], "peak_vram_mb": out["peak_vram_mb"],
                         "raw_output": out["text"], "repairs": repairs, "errors": errors, "exception": error})
        final = parsed
        if not errors or error:
            break
        # Catatan digabung ke pesan user yang sama supaya template chat tetap valid.
        note = rejection_note(item, parsed, errors, evidence)
        current = messages[:-1] + [{"role": "user", "content": messages[-1]["content"] + "\n\n" + note}]
    last = attempts[-1]
    if not last["errors"]:
        technical = "OK"
    elif "INPUT_TOO_LONG" in last["errors"]:
        technical = "INPUT_TOO_LONG"
    elif "MODEL_ERROR" in last["errors"]:
        technical = "MODEL_ERROR"
    elif "PARSE_FAILED" in last["errors"]:
        technical = "PARSE_FAILED"
    else:
        technical = "VERIFICATION_FAILED"
    return {"experiment": EXPERIMENT, "review_id": base, "item": item,
            "screening": "S1" if is_s1(item) else "S2", "technical_status": technical,
            "status": final.get("status") if technical == "OK" and final else None,
            "raw_status": locked_status, "long_bukti": long_bukti_count(final), "final_answer": final,
            "first_pass": not attempts[0]["errors"], "oom": any("out of memory" in (a["exception"] or "").lower()
                                                                for a in attempts),
            "total_latency_s": round(sum(a["latency_s"] for a in attempts), 3),
            "input_tokens": attempts[0]["input_tokens"], "attempts": attempts}


def run_experiment(generate, cases, results_path, progress=print):
    """cases: keluaran retrieval_adapter. Pertanyaan tanpa evidence dicatat tanpa memanggil model."""
    results_path = Path(results_path)
    done = set()
    if results_path.exists():
        for line in results_path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            done.add((row["review_id"], row["item"]))
    with results_path.open("a", encoding="utf-8") as sink:
        for number, case in enumerate(cases, 1):
            base, item = case["review_id"], case["criterion"]["id"]
            if (base, item) in done:
                continue
            evidence = case["evidence"]
            if case["metadata"]["evidence_status"] == "EVIDENCE_NOT_RETRIEVED":
                row = {"experiment": EXPERIMENT, "review_id": base, "item": item,
                       "screening": "S1" if is_s1(item) else "S2", "technical_status": "EVIDENCE_NOT_RETRIEVED",
                       "status": None, "raw_status": None, "long_bukti": 0, "first_pass": False, "oom": False,
                       "total_latency_s": 0.0, "input_tokens": None,
                       "attempts": [{"attempt": 1, "latency_s": 0.0, "input_tokens": None, "output_tokens": None,
                                     "peak_vram_mb": None, "raw_output": "", "errors": ["EVIDENCE_NOT_RETRIEVED"],
                                     "exception": None}]}
            else:
                row = run_one(generate, base, item, build_messages(base, item, case["criterion"]["question"], evidence), evidence)
            row["evidence_status"] = case["metadata"]["evidence_status"]
            sink.write(json.dumps(row, ensure_ascii=False) + "\n")
            sink.flush()
            progress(f"{number}/{len(cases)} {base} {item} {row['technical_status']} {row['total_latency_s']}s")


def _percentile(values, p):
    values = sorted(values)
    if not values:
        return None
    k = (len(values) - 1) * p
    low, high = math.floor(k), math.ceil(k)
    return round(values[low] + (values[high] - values[low]) * (k - low), 3)


def classification(rows, labels, classes):
    """Jawaban gagal teknis dihitung salah, dengan prediksi FAILED pada confusion matrix."""
    pairs = []
    excluded = 0
    for row in rows:
        gold = labels.get((row["review_id"], row["item"]))
        if gold not in classes:
            excluded += 1
            continue
        pairs.append((gold, row["status"] or "FAILED"))
    matrix = {g: {p: 0 for p in (*classes, "FAILED")} for g in classes}
    for gold, pred in pairs:
        matrix[gold][pred] += 1
    per_class, f1s = {}, []
    for cls in classes:
        tp = matrix[cls][cls]
        fp = sum(matrix[g][cls] for g in classes if g != cls)
        fn = sum(matrix[cls].values()) - tp
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[cls] = {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4),
                          "support": sum(matrix[cls].values())}
        f1s.append(f1)
    correct = sum(g == p for g, p in pairs)
    return {"n": len(pairs), "excluded_labels": excluded, "accuracy": round(correct / len(pairs), 4) if pairs else None,
            "macro_f1": round(sum(f1s) / len(f1s), 4) if pairs else None, "per_class": per_class,
            "confusion_matrix": matrix}


def _category(statuses):
    """statuses: daftar status K1, K2, K3. None berarti gagal teknis."""
    for number, status in enumerate(statuses, 1):
        if status is None:
            return None
        if status == "MATCH":
            return number
    return 4


def category_metrics(rows, labels):
    by_case = defaultdict(dict)
    for row in rows:
        if row["screening"] == "S2":
            by_case[row["review_id"]][row["item"]] = row["status"]
    n = correct = undetermined = excluded = 0
    matrix = defaultdict(Counter)
    for base, statuses in by_case.items():
        gold_statuses = [labels.get((base, i)) for i in S2_ITEMS]
        if any(s not in CLASSES["S2"] for s in gold_statuses):
            excluded += 1
            continue
        gold = _category(gold_statuses)
        pred = _category([statuses.get(i) for i in S2_ITEMS])
        n += 1
        undetermined += pred is None
        correct += pred == gold
        matrix[str(gold)][str(pred)] += 1
    return {"n": n, "excluded": excluded, "accuracy": round(correct / n, 4) if n else None,
            "undetermined": undetermined, "confusion_matrix": {k: dict(v) for k, v in matrix.items()}}


def operational(rows):
    latencies = [r["total_latency_s"] for r in rows]
    tokens = [r["input_tokens"] for r in rows if r["input_tokens"] is not None]
    vram = [a["peak_vram_mb"] for r in rows for a in r["attempts"] if a["peak_vram_mb"] is not None]
    outputs = [(a["output_tokens"], a["latency_s"]) for r in rows for a in r["attempts"]
               if a["output_tokens"] and a["latency_s"]]
    technical = Counter(r["technical_status"] for r in rows)
    errors = Counter(e for r in rows for e in r["attempts"][-1]["errors"])
    n = len(rows)
    return {"n": n, "first_pass_rate": round(sum(r["first_pass"] for r in rows) / n, 4) if n else None,
            "final_ok_rate": round(technical["OK"] / n, 4) if n else None, "technical_status": dict(technical),
            "final_errors": dict(errors), "oom_count": sum(r["oom"] for r in rows),
            "attempts_total": sum(len(r["attempts"]) for r in rows),
            "latency_s": {"mean": round(statistics.mean(latencies), 3) if latencies else None,
                          "p50": _percentile(latencies, .5), "p95": _percentile(latencies, .95),
                          "max": max(latencies) if latencies else None, "total": round(sum(latencies), 3)},
            "input_tokens": {"mean": round(statistics.mean(tokens), 1) if tokens else None,
                             "p50": _percentile(tokens, .5), "p95": _percentile(tokens, .95),
                             "max": max(tokens) if tokens else None},
            "peak_vram_mb": {"p50": _percentile(vram, .5), "max": max(vram) if vram else None},
            "output_tokens_per_s": round(sum(o for o, _ in outputs) / sum(l for _, l in outputs), 2) if outputs else None}


def final_rows(rows):
    """Reduksi 8 pertanyaan S1 menjadi 3 output: 6 aspek digabung dengan aturan kode menjadi GEN-II.B.1."""
    result = [r for r in rows if r["item"] not in B1_QUESTIONS]
    aspects = defaultdict(dict)
    for row in rows:
        if row["item"] in B1_QUESTIONS:
            aspects[row["review_id"]][row["item"]] = row
    for base, found in aspects.items():
        def combine(field):
            values = [found[i][field] if i in found else None for i in B1_QUESTIONS]
            if any(v is None for v in values):
                return None
            return "NOT_PASS" if "NOT_PASS" in values else "PASS"
        result.append({"review_id": base, "item": B1, "screening": "S1", "status": combine("status"),
                       "raw_status": combine("raw_status"),
                       "failed_aspects": [i for i in B1_QUESTIONS if i not in found or found[i]["status"] is None]})
    return result


def _with_raw(rows):
    return [{**r, "status": r.get("raw_status")} for r in rows]


def evaluate(results_path, labels):
    rows = [json.loads(line) for line in Path(results_path).read_text(encoding="utf-8").splitlines()]
    finals = final_rows(rows)
    def by_screening(data, screening):
        return classification([r for r in data if r["screening"] == screening], labels, CLASSES[screening])
    return {"label_note": "Label adalah silver dari model guru, bukan golden set manusia.",
            "operational": operational(rows),
            "screening1": by_screening(finals, "S1"), "screening2": by_screening(finals, "S2"),
            "category": category_metrics(finals, labels),
            "status_only": {"note": "Status jawaban model tanpa memperhitungkan penolakan verifier.",
                            "screening1": by_screening(_with_raw(finals), "S1"),
                            "screening2": by_screening(_with_raw(finals), "S2"),
                            "category": category_metrics(_with_raw(finals), labels)},
            "predicted_status": {s: dict(Counter(r["raw_status"] for r in rows if r["screening"] == s)) for s in ("S1", "S2")},
            "long_bukti": sum(r["long_bukti"] for r in rows),
            "per_item": {item: classification([r for r in finals if r["item"] == item], labels,
                                              CLASSES["S1" if is_s1(item) else "S2"])
                         for item in S1_ITEMS + S2_ITEMS},
            "operational_per_screening": {s: operational([r for r in rows if r["screening"] == s])
                                          for s in ("S1", "S2")}}


def metric_rows(summary):
    op = summary["operational"]
    return [{"n": op["n"], "s1_accuracy": summary["screening1"]["accuracy"],
             "s1_macro_f1": summary["screening1"]["macro_f1"], "s2_accuracy": summary["screening2"]["accuracy"],
             "s2_macro_f1": summary["screening2"]["macro_f1"], "category_accuracy": summary["category"]["accuracy"],
             "category_undetermined": summary["category"]["undetermined"], "first_pass_rate": op["first_pass_rate"],
             "s1_status_only_accuracy": summary["status_only"]["screening1"]["accuracy"],
             "s2_status_only_accuracy": summary["status_only"]["screening2"]["accuracy"],
             "final_ok_rate": op["final_ok_rate"], "oom_count": op["oom_count"],
             "latency_mean_s": op["latency_s"]["mean"], "latency_p95_s": op["latency_s"]["p95"],
             "latency_total_s": op["latency_s"]["total"], "input_tokens_p50": op["input_tokens"]["p50"],
             "input_tokens_max": op["input_tokens"]["max"], "peak_vram_max_mb": op["peak_vram_mb"]["max"],
             "output_tokens_per_s": op["output_tokens_per_s"]}]


def review_cases(results_path, cases):
    """Satu kasus per pertanyaan: jawaban model dan evidence yang dilihat model. Label silver sengaja tidak disertakan."""
    by_key = {(c["review_id"], c["criterion"]["id"]): c for c in cases}
    result = []
    for line in Path(results_path).read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        case = by_key[(row["review_id"], row["item"])]
        last = row["attempts"][-1]
        result.append({"review_id": row["review_id"], "item": row["item"], "screening": row["screening"],
                       "question": case["criterion"]["question"], "rubric": case["criterion"]["rubric"],
                       "technical_status": row["technical_status"], "model_status": row["status"],
                       "answer": row.get("final_answer") or parse_json(last["raw_output"]), "raw_output": last["raw_output"],
                       "errors": last["errors"], "evidence": case["evidence"]})
    return result


def load_reviews(path):
    """Penilaian terakhir untuk satu query yang dipakai, sehingga penilaian bisa dikoreksi."""
    reviews = {}
    if Path(path).exists():
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            reviews[(row["review_id"], row["item"])] = row
    return reviews


def save_review(path, review):
    with Path(path).open("a", encoding="utf-8") as sink:
        sink.write(json.dumps(review, ensure_ascii=False) + "\n")


def _agreement(pairs):
    return {"n": len(pairs), "agree": sum(a == b for a, b in pairs),
            "rate": round(sum(a == b for a, b in pairs) / len(pairs), 4) if pairs else None}


def review_summary(results_path, reviews, labels):
    """Membandingkan manusia dengan model dan silver pada 3 output S1 dan K1-K3, setelah 6 aspek digabung."""
    rows = [json.loads(line) for line in Path(results_path).read_text(encoding="utf-8").splitlines()]
    decided = {k: r["human_status"] for k, r in reviews.items() if r["human_status"] != "TIDAK_BISA_DINILAI"}
    finals = final_rows(rows)
    for base in {r["review_id"] for r in rows}:
        values = [decided.get((base, i)) for i in B1_QUESTIONS]
        if all(values):
            decided[(base, B1)] = "NOT_PASS" if "NOT_PASS" in values else "PASS"
    model, raw, silver, disagreements = defaultdict(list), defaultdict(list), defaultdict(list), []
    for row in finals:
        key = (row["review_id"], row["item"])
        human = decided.get(key)
        if not human:
            continue
        predicted, gold = row["status"] or "FAILED", labels.get(key)
        model[row["screening"]].append((human, predicted))
        raw[row["screening"]].append((human, row["raw_status"] or "FAILED"))
        valid_gold = gold in CLASSES[row["screening"]]
        if valid_gold:
            silver[row["screening"]].append((human, gold))
        if human != predicted or (valid_gold and human != gold):
            note = reviews.get(key, {}).get("note", "")
            disagreements.append({"review_id": key[0], "item": key[1], "human": human, "model": predicted,
                                  "model_raw": row["raw_status"], "silver": gold, "note": note})
    categories = {}
    for base in {r["review_id"] for r in rows}:
        statuses = [decided.get((base, i)) for i in S2_ITEMS]
        predicted = [next((r["status"] for r in rows if r["review_id"] == base and r["item"] == i), None) for i in S2_ITEMS]
        categories[base] = {"human": _category(statuses), "model": _category(predicted)}
    return {"total_queries": len(rows), "reviewed": len(reviews),
            "cannot_assess": sum(r["human_status"] == "TIDAK_BISA_DINILAI" for r in reviews.values()),
            "human_vs_model": {s: _agreement(model[s]) for s in ("S1", "S2")},
            "human_vs_model_status_only": {s: _agreement(raw[s]) for s in ("S1", "S2")},
            "human_vs_silver": {s: _agreement(silver[s]) for s in ("S1", "S2")},
            "citations_rejected": sum(r.get("citations_ok") == "TIDAK" for r in reviews.values()),
            "evidence_insufficient": sum(r.get("evidence_sufficient") == "TIDAK" for r in reviews.values()),
            "category_by_document": categories, "disagreements": disagreements}
