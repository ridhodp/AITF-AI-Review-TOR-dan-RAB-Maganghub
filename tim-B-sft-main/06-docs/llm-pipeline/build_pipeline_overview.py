#!/usr/bin/env python3
"""Bangun pipeline-overview.html dari kode dan dataset. Semua contoh diambil dari file kecuali yang berlabel ilustrasi."""
from __future__ import annotations

import csv
import html
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
WT = HERE.parents[1]
DATA = WT / "dataset"
sys.path.insert(0, str(WT / "04-llm" / "src"))
import tor_experiment as te  # noqa: E402
from build_tor_experiment import SECTION_MAP  # noqa: E402
from retrieval_adapter import REQUIRED_SECTIONS, USES_REFERENCE  # noqa: E402

DOC = "4485.AEC.001__2026__8d8800a6"
ITEMS = (*te.S1_QUESTIONS, *te.S2_ITEMS)
SHORT = {i: i.replace("GEN-II.B.1-", "").replace("GEN-", "").replace("KAT-", "") for i in ITEMS}
PII = re.compile(r"(?<!\d)\d{18}(?!\d)|[\w.+-]+@[\w-]+\.[\w.]+|(?<!\d)08\d{8,11}(?!\d)")
E = html.escape


def safe(text):
    assert not PII.search(text), "PII di contoh"
    return text


def cut(text, n=300):
    return text if len(text) <= n else text[:n] + "…"


def code(obj, label=None):
    body = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=2)
    tag = f'<div class="src">{E(label)}</div>' if label else ""
    return f'{tag}<pre><code>{E(safe(body))}</code></pre>'


def badge(s):
    cls = {"PASS": "ok", "MATCH": "ok", "NOT_PASS": "no", "NOT_MATCH": "no"}.get(s, "na")
    return f'<span class="b {cls}">{E(s)}</span>'


# ---------- data ----------
stats = json.loads((DATA / "stats.json").read_text())
inputs = {r["id"]: r for r in map(json.loads, (DATA / "inputs.jsonl").open())}
rows = {r["id"]: r for r in map(json.loads, (DATA / "tor_screening.v1.jsonl").open())}
meta = [json.loads(l) for l in (DATA / "synthetic_meta.jsonl").read_text().splitlines()]
inv = list(csv.DictReader((DATA / "inventory.csv").open()))
s2q = {r["query_id"]: r["query"] for r in json.loads(Path("/Users/rpurusa/Downloads/aitf/04-llm/sft/tor_s2_kategori.json").read_text())}
extracted = json.loads((DATA / "extracted" / f"{DOC}.json").read_text())
presidio = (DATA / "presidio_report.md").read_text()
tok = json.loads((DATA / "token_stats.json").read_text())
TI = tok["items"]


def case_input(rid):
    r = inputs[rid]
    return {"review_id": r["document_id"], "criterion": {"id": r["item"]},
            "evidence": [{**{k: e[k] for k in ("evidence_id", "role", "source", "provenance")}, "text": cut(e["text"])}
                         for e in r["evidence"]],
            "metadata": {"evidence_status": r["evidence_status"], "masked": True}}


def case_output(rid):
    return json.loads(rows[rid]["messages"][2]["content"])


def pick(item, label=None):
    rid = f"{DOC}::{item}"
    if label is None or rows[rid]["label"] == label:
        return rid
    return next(k for k, v in rows.items() if v["item"] == item and v["label"] == label and not v["synthetic"])


# ---------- 14 tahap ----------
sched = next(s for s in extracted["sections"] if "schedule" in s["jenis"])
sched_text = sched["teks"][sched["teks"].find("Jadwal pelaksanaan"):][:500]
when = inputs[f"{DOC}::GEN-II.B.1-WHEN"]
rank_rows = "".join(f"<tr><td>TOR{i}</td><td>{E(e['source'])}</td><td>{E(e['provenance'])}</td><td>{E(cut(e['text'], 90))}</td></tr>"
                    for i, e in enumerate(when["evidence"], 1))
first = next(s for s in extracted["sections"] if len(s["teks"]) > 200 and s["bagian"] != "Sampul")
chunk = {"section": first["bagian"], "page": first["halaman"], "text": cut(first["teks"], 260)}
retr_example = json.loads(next((WT / "04-llm/experiments/retrieval_extracted").rglob("*WHEN*.json")).read_text()) \
    if list((WT / "04-llm/experiments/retrieval_extracted").rglob("*WHEN*.json")) else None
if retr_example:
    for r in retr_example["hasil_per_chunk_tor"]:
        for c in r["chunk_tor"]:
            c["text"] = cut(c["text"], 120)
            c["top_k"] = c["top_k"][:1]
    retr_example["hasil_per_chunk_tor"] = retr_example["hasil_per_chunk_tor"][:2]
where_rid = pick("GEN-II.B.1-WHERE")
where_msgs = inputs[where_rid]["messages"]
user_cut = where_msgs[1]["content"]
user_cut = re.sub(r"(<evidence[^>]*>\n)(.{200}).*?(\n</evidence>)", lambda m: m.group(1) + m.group(2) + "…" + m.group(3), user_cut, flags=re.S)
noloc = next(m for m in meta if m["scenario"] == "no_physical_location")
noloc_ans = case_output(f"{noloc['document_id']}::GEN-II.B.1-WHERE")
agg = {SHORT[i]: rows[f"{DOC}::{i}"]["label"] for i in te.B1_QUESTIONS}
agg_status = "PASS" if all(v == "PASS" for v in agg.values()) else "NOT_PASS"
train_line = {"messages": [{"role": m["role"], "content": cut(m["content"], 160)} for m in rows[f"{DOC}::KAT-K3"]["messages"]]}

STAGES = [
    ("Sumber dokumen", "Kumpulkan TOR, acuan, dan Panduan Pengecekan dari Drive sync.",
     "Folder `01-source-data/tor/masked/` dan `drive-sync/tor-masking-*`, `pasangan-tor-rab/`.",
     "Hitung SHA-256 dan shingle 5 kata, buang duplikat (Jaccard ≥0,95), tentukan `base_doc_id` dari kode RO pendek atau kemiripan teks lintas tahun.",
     "`dataset/inventory.csv`, `pairing_review.csv`.",
     code({"pdf_tor": len(inv) - sum(r['reason'].startswith('bagian') for r in inv),
            "status": dict(Counter(r["status"] for r in inv)),
            "accepted_unik": sum(r["status"] == "accepted" for r in inv),
            "base_doc_id_unik": len({r["base_doc_id"] for r in inv if r["status"] == "accepted"}),
            "acuan": ["Kepmen", "SBPI", "8 klaster PKPN"], "tidak_dipakai": ["RPJMN", "RKP"]}, "dataset/inventory.csv (diringkas)"),
     [1, 17]),
    ("Ekstraksi PDF", "Ubah PDF jadi section teks, termasuk tabel dan jadwal berwarna.",
     "PDF TOR.", "`tor_extract.extract`: heading jadi section, baris tabel jadi kalimat, sel berwarna jadi nama bulan, tabel lintas halaman digabung.",
     "JSON section: `bagian`, `halaman`, `teks`, `jenis`.",
     code(sched_text, f"dataset/extracted/{DOC}.json (section {sched['bagian']})"), [1, 2, 18]),
    ("Chunking per section", "Pecah section jadi chunk ≤120 kata tanpa memotong baris.",
     "Section hasil ekstraksi.", "`tor_rank.chunk_section`: baris tabel dan jadwal tetap utuh.", "Chunk dengan `section`, `text`, `page`.",
     code(chunk, f"dataset/extracted/{DOC}.json (dipotong)"), []),
    ("Retrieval Top-5", "Ambil 5 chunk untuk tiap pertanyaan, selalu 5, tanpa threshold.",
     "Chunk + pertanyaan + rubrik + `QUERY_TERMS`.", "`tor_rank.rank_chunks`: BM25 + bonus 2,0 untuk section dari `SECTION_MAP`.",
     "5 chunk berperingkat, lalu adapter dapat menambah section wajib yang hilang (`TOR_SECTION_FALLBACK`).",
     f'<div class="src">dataset/inputs.jsonl ({DOC}::WHEN)</div><div class="tw"><table><tr><th>ID</th><th>Section</th><th>Asal</th><th>Teks</th></tr>{rank_rows}</table></div>',
     [3, 4, 5]),
    ("Format retrieval + adapter", "Samakan format output tim retrieval dengan input LLM.",
     "JSON per pertanyaan: `tor`, `checklist`, `pengaturan`, `hasil_per_chunk_tor`.",
     "`retrieval_adapter.build_case`: dedup, buang footer, pulihkan section wajib, pilih REF, beri `evidence_status`.",
     "Kasus: `criterion`, `evidence[]`, `metadata.evidence_status` (OK / PARTIAL / EVIDENCE_NOT_RETRIEVED, model dilewati).",
     (code(retr_example, "04-llm/experiments/retrieval_extracted/…WHEN.json (dipotong)") if retr_example else "")
     + code(case_input(f"{DOC}::GEN-II.B.1-WHEN"), "hasil adapter, dataset/inputs.jsonl"), []),
    ("Presidio", "Masking data pribadi setelah Top-K, sebelum input final.",
     "Teks evidence.", "`dataset/scripts/pii_mask.py`: recognizer NIP, telepon, email, nama berkonteks tanda tangan. Placeholder konsisten per dokumen, peta tidak disimpan.",
     "Teks dengan `[PERSON_1]`, `[NIP_1]`, `[EMAIL_1]`, `[PHONE_1]`.",
     '<div class="src">(contoh ilustrasi, data fiktif)</div><div class="ba"><div><b>Sebelum</b><pre><code>Menyetujui,\nKepala Biro Perencanaan\nBudi Santoso Fiktif\nNIP. 1990 0101 2020 01 1 001\nbudi.fiktif(at)contoh.test, 0812-3456-7890</code></pre></div>'
     '<div><b>Sesudah</b><pre><code>Menyetujui,\nKepala Biro Perencanaan\n[PERSON_1]\nNIP. [NIP_1]\n[EMAIL_1], [PHONE_1]</code></pre></div></div>'
     + code("\n".join(l for l in presidio.splitlines() if l.startswith("|")), "dataset/presidio_report.md (Gerbang 3)")
     + '<p class="note">Target: NIP dan email 100%, nama ≥95%. Hasil: semua 100% pada 120 sampel palsu.</p>', [13]),
    ("Prompt + rubrik S1", "Satu prompt per pertanyaan, dibentuk `build_messages`.",
     "Kasus adapter.", "System `SYSTEM_S1` (+ `REFERENCE_RULE` bila ada REF), user berisi REVIEW, KRITERIA, RUBRIK, EVIDENCE.",
     "`messages` = [system, user].", code(user_cut, f"dataset/inputs.jsonl ({where_rid}, evidence dipotong)"), [6, 7]),
    ("Inferensi Qwen2.5-3B", "Model menjawab JSON per pertanyaan.",
     "`messages`.", "Qwen2.5-3B-Instruct di Colab L4, bf16, puncak ±6,5 GB. Untuk dataset, jawaban dibuat model guru lewat 9Router.",
     "JSON mentah.", code(case_output(where_rid), f"jawaban model guru, dataset/tor_screening.v1.jsonl ({SHORT['GEN-II.B.1-WHERE']})"), [8]),
    ("Repair + verifier", "Perbaiki hal mekanis, lalu tolak jawaban yang kutipannya tidak ada di evidence.",
     "JSON mentah + evidence.", "`repair_answer`: perbaiki `evidence_id` yang salah tunjuk, rapikan duplikat. `verify`: status sah, ada SESUAI untuk PASS, kutipan persis.",
     "Daftar error, kosong berarti lolos.",
     '<div class="src">(contoh ilustrasi)</div>' + code({"sebelum": {"status": "PASS", "findings": [{"finding_type": "SESUAI", "tor_evidence_id": "TOR3", "tor_quote": "kutipan yang sebenarnya ada di TOR1"}]},
                                                        "repair": "tor_evidence_id TOR3 → TOR1 (kutipan hanya cocok di TOR1)",
                                                        "verify_sesudah": [], "contoh_gagal": ["QUOTE_NOT_IN_EVIDENCE"]}), [8]),
    ("Agregasi S1", "8 pertanyaan diringkas jadi 3 output.",
     "8 status.", "II.A.1 dan II.B.2 langsung. II.B.1 PASS hanya bila 6 aspek 5W+1H PASS.", "3 status PASS/NOT_PASS.",
     f'<div class="src">dataset/tor_screening.v1.jsonl ({DOC})</div><div class="tw"><table><tr>{"".join(f"<th>{k}</th>" for k in agg)}<th>II.B.1</th></tr>'
     f'<tr>{"".join(f"<td>{badge(v)}</td>" for v in agg.values())}<td>{badge(agg_status)}</td></tr></table></div>'
     + code(noloc_ans, f"RO tanpa lokasi fisik: {noloc['document_id']} (sintetis no_physical_location)"), [7]),
    ("Screening 2", "Kategori K1–K3 MATCH/NOT_MATCH, K4 aturan cadangan.",
     "Evidence TOR + REF definisi Kepmen.", "`SYSTEM_S2`, MATCH wajib kutipan TOR. K4 = semua K1–K3 NOT_MATCH (belum final).",
     "3 status + K4.", code(case_output(f"{DOC}::KAT-K3"), f"dataset/tor_screening.v1.jsonl ({DOC}::K3)"), [10, 11]),
    ("Human-in-the-loop", "Reviewer menilai jawaban model.",
     "Jawaban model + evidence.", "Web app review lokal (`human_review_app.py`), tiap penilaian wajib beralasan.",
     "Tabel model vs manusia.",
     '<div class="src">(contoh ilustrasi berdasarkan ringkasan v7)</div><div class="tw"><table><tr><th>Item</th><th>Model</th><th>Manusia</th></tr>'
     f'<tr><td>II.A.1</td><td>{badge("NOT_PASS")}</td><td>{badge("PASS")}</td></tr><tr><td>WHERE</td><td>{badge("NOT_PASS")}</td><td>{badge("PASS")}</td></tr>'
     f'<tr><td>WHEN</td><td>{badge("PASS")}</td><td>{badge("PASS")}</td></tr><tr><td>WHAT</td><td>{badge("PASS")}</td><td>{badge("belum dinilai")}</td></tr>'
     f'<tr><td>K1–K3</td><td>{badge("NOT_MATCH")}</td><td>{badge("belum dinilai")}</td></tr></table></div>', [9, 12]),
    ("Hasil analisis", "Ringkasan eksperimen v5–v7.", "Output v7.", "Bandingkan dengan reviewer.", "Lihat bagian Hasil Analisis.",
     '<p><a href="#hasil">Ke bagian Hasil Analisis</a></p>', [9, 10]),
    ("Pipeline dataset", "200 TOR × 11 pertanyaan untuk LoRA.", "171 TOR asli + 29 sintetis.",
     "Inventaris, ekstraksi, split, sintetis, Presidio, input, model guru, validator.", "2.200 baris, `train/val/test.jsonl`.",
     code(train_line, f"dataset/train.jsonl (satu baris, dipotong)") + '<p><a href="#dataset">Ke Dataset Overview</a></p>', [15, 16]),
]

ISSUES = [
    (1, "Ekstraksi", "Tabel jadwal berwarna hilang saat ekstraksi", "WHEN tidak menemukan jadwal", "Sel berwarna dikonversi menjadi kalimat bulan, baris tabel menjadi kalimat", "Selesai"),
    (2, "Ekstraksi", "Baris tanda tangan `Yogyakarta, Juni 2025` masuk ke chunk risiko", "Evidence risiko kotor, bisa salah dipakai sebagai WHERE", "Filter blok tanda tangan sebelum chunking", "Rencana"),
    (3, "Retrieval", "Dulu evidence kurang dari 5 karena threshold", "Model kekurangan konteks", "Selalu Top-5 tanpa threshold", "Selesai"),
    (4, "Retrieval", "WHERE tidak mendapat chunk Dasar Hukum Yogyakarta", "WHERE bisa NOT_PASS keliru", "Bonus section Dasar Hukum/Gambaran Umum untuk WHERE", "Rencana"),
    (5, "Retrieval", "II.A.1 tidak mendapat SBPI dari acuan", "II.A.1 berbeda dengan manusia", "Masukkan SBPI dan 8 klaster PKPN sebagai evidence II.A.1", "Rencana"),
    (6, "Rubrik", "Rubrik awal tidak mengikuti Panduan Pengecekan", "Jawaban tidak sesuai standar reviewer", "Rubrik ditulis ulang per Panduan", "Selesai"),
    (7, "Output", "5W+1H satu pertanyaan, ada status TIDAK_RELEVAN", "Output sulit dinilai", "8 pertanyaan → 3 output, hanya PASS/NOT_PASS", "Selesai"),
    (8, "Inferensi", "JSON model kadang rusak / tidak lolos verifier", "Baris gagal diproses", "`repair_answer` + `verify`; v7 lolos 10/11", "Sebagian"),
    (9, "Evaluasi", "Model vs manusia hanya cocok 5/7", "Akurasi belum cukup", "Perbaiki retrieval (no. 4–5), lalu LoRA", "Rencana"),
    (10, "S2", "v7 semua NOT_MATCH, v5 K2 MATCH", "S2 belum bisa dipercaya", "Tambah contoh K1–K3, review manusia", "Rencana"),
    (11, "S2", "Aturan K4 dan pemakaian referensi K1–K3 belum final", "Label S2 bisa berubah", "Putuskan bersama tim", "Perlu keputusan"),
    (12, "Review manusia", "Form review banyak default; K1–K3 belum direview", "Data evaluasi kurang", "Isi lengkap, wajib alasan", "Rencana"),
    (13, "Presidio", "NIP asli ada di 98 dari 171 TOR \"masked\"", "Risiko kebocoran data", "NIP → `[NIP_n]`; Presidio + recognizer khusus; recall 100% pada 120 sampel palsu", "Selesai"),
    (14, "Lingkungan", "Notebook menjalankan kode lama", "Hasil salah tafsir", "Cek versi di sel pertama, upload ulang zip", "Selesai"),
    (15, "Dataset", "Sintetis 29 dari 165 dokumen train; 9 dari 11 pertanyaan minoritas <30%", "Model cenderung PASS / NOT_MATCH", "Tambah sintetis (>200, perlu persetujuan) atau bobot kelas", "Perlu keputusan"),
    (16, "Dataset", "Label dari model guru, bukan golden", "Evaluasi bisa bias", "Review manusia 35 TOR val/test (385 pertanyaan)", "Rencana"),
    (17, "Infrastruktur", "Kode belum di-commit; disk tipis", "Kode bisa hilang", "Commit worktree, kosongkan disk", "Rencana"),
    (18, "Ekstraksi", "±13% baris jadwal `jadwal tidak terbaca`", "WHEN bisa NOT_PASS keliru", "Perbaiki sel hijau, tanda `x`, header lintas halaman", "Rencana"),
]
STATUS_CLS = {"Selesai": "ok", "Sebagian": "warn", "Rencana": "na", "Perlu keputusan": "no"}


def md(text):
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", E(text))



# ---------- render ----------
def flow(labels, color, prefix, anchors=None):
    w, gap = 128, 18
    boxes = []
    for i, label in enumerate(labels):
        x = i * (w + gap)
        href = (anchors or {}).get(i, f"#{prefix}{i + 1}")
        lines = label.split("\n")
        texts = "".join(f'<text x="{x + w / 2}" y="{34 + 15 * k - 7 * (len(lines) - 1)}" text-anchor="middle">{E(t)}</text>' for k, t in enumerate(lines))
        arrow = f'<path d="M{x + w + 2} 34 h{gap - 6}" class="ar" marker-end="url(#m)"/>' if i < len(labels) - 1 else ""
        boxes.append(f'<a href="{href}"><rect x="{x}" y="6" width="{w}" height="56" rx="10" style="--c:{color}"/>{texts}</a>{arrow}')
    width = len(labels) * (w + gap)
    return (f'<div class="flow"><svg viewBox="-2 0 {width} 70" width="{width}" height="70" role="img">'
            '<defs><marker id="m" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto">'
            '<path d="M0 0L10 5L0 10z" class="ah"/></marker></defs>' + "".join(boxes) + "</svg></div>")


stage_html = []
for n, (name, goal, inp, proc, out, ex, iss) in enumerate(STAGES, 1):
    issues = "".join(f'<a class="chip {STATUS_CLS[ISSUES[k - 1][5]]}" href="#m{k}">#{k} {E(ISSUES[k - 1][2][:48])}</a>' for k in iss)
    stage_html.append(f'''<li class="step" id="t{n}"><span class="dot">{n}</span><div class="sbody">
<h3>{E(name)}</h3><p class="goal">{md(goal)}</p>
<div class="io"><div><small>Input</small>{md(inp)}</div><span class="arr">→</span><div><small>Proses</small>{md(proc)}</div><span class="arr">→</span><div><small>Output</small>{md(out)}</div></div>
<details><summary>Lihat contoh</summary>{ex}</details>
{f'<div class="issues">{issues}</div>' if issues else ""}</div></li>''')

query_cards = []
for item in ITEMS:
    s1 = te.is_s1(item)
    rid = pick(item)
    question = re.search(r"KRITERIA [^:]+: (.*)", inputs[rid]["messages"][1]["content"]).group(1)
    doc_note = "" if rid.startswith(DOC) else f" (dokumen lain: {rid.split('::')[0]})"
    query_cards.append(f'''<article class="card q" data-s="{'S1' if s1 else 'S2'}" id="q-{SHORT[item]}"><h3>{E(SHORT[item])} {badge(rows[rid]["label"])}</h3>
<p class="qq">{E(question)}</p><dl><dt>Rubrik</dt><dd>{E(te.RUBRIC[item])}</dd>
<dt>Section dicari</dt><dd>{E(", ".join(SECTION_MAP[item]))}{" · wajib: " + E(", ".join(REQUIRED_SECTIONS[item])) if item in REQUIRED_SECTIONS else ""}</dd>
<dt>Token Qwen</dt><dd>input rata-rata {TI[item]["input_mean"]:,} · p95 {TI[item]["input_p95"]:,} · maks {TI[item]["input_max"]:,}; output rata-rata {TI[item]["output_mean"]} · contoh ini {tok["per_row_total"][rid]:,} total</dd>
<dt>Acuan (REF)</dt><dd>{"Ya" if item in USES_REFERENCE else "Tidak"}</dd><dt>System prompt</dt><dd><a href="#sys-{'s1' if s1 else 's2'}">{'SYSTEM_S1' if s1 else 'SYSTEM_S2'}</a>{" + REFERENCE_RULE" if s1 and item in USES_REFERENCE else ""}</dd></dl>
<details><summary>Input JSON{E(doc_note)}</summary>{code(case_input(rid))}</details>
<details open><summary>Output JSON</summary>{code(case_output(rid))}</details></article>''')
query_cards.append(f'''<article class="card q" data-s="S2" id="q-K4"><h3>K4 {badge("belum final")}</h3>
<p class="qq">Bukan pertanyaan LLM. Aturan cadangan berbasis kode.</p>
{code("jika K1, K2, dan K3 semua NOT_MATCH:\n    kategori = K4\nselain itu:\n    kategori = K terkecil yang MATCH", "(contoh ilustrasi, aturan belum diputuskan tim)")}</article>''')

labels_train = stats["labels"]["train"]
bars = []
for item, c in labels_train.items():
    total = sum(c.values())
    pos = c.get("PASS", 0) + c.get("MATCH", 0)
    low = min(pos, total - pos) / total < 0.3
    bars.append(f'<div class="bar"><span class="bl">{E(SHORT.get(item, item))}{" ⚠" if low else ""}</span><div class="bt">'
                f'<i class="ok" style="width:{100 * pos / total:.1f}%">{pos}</i><i class="no" style="width:{100 - 100 * pos / total:.1f}%">{total - pos}</i></div></div>')
SCEN_DESC = {"section_removed": ("Hapus Risiko, Timeline, atau Penerima Manfaat", "NOT_PASS"),
             "weakened_content": ("Isi dibuat kabur", "NOT_PASS"), "evidence_elsewhere": ("Bukti dipindah ke section lain", "PASS"),
             "no_physical_location": ("RO dukungan manajemen", "WHERE PASS"), "broken_table": ("Jadwal tidak terbaca", "Tanpa bulan karangan"),
             "k1_positive": ("Tambah ciri K1", "K1 MATCH"), "k1_negative": ("Hapus ciri K1", "K1 NOT_MATCH"),
             "k2_positive": ("Tambah ciri K2", "K2 MATCH"), "k2_negative": ("Hapus ciri K2", "K2 NOT_MATCH"),
             "k3_positive": ("Tambah ciri K3", "K3 MATCH"), "k3_negative": ("Hapus ciri K3", "K3 NOT_MATCH")}
scen_rows = "".join(f"<tr><td><code>{k}</code></td><td>{E(SCEN_DESC[k][0])}</td><td>{E(SCEN_DESC[k][1])}</td><td>{v}</td></tr>"
                    for k, v in stats["scenarios"].items())
count = Counter(i[5] for i in ISSUES)
issue_rows = "".join(f'<tr id="m{n}" data-tahap="{E(t)}" data-status="{E(s)}"><td>{n}</td><td>{E(t)}</td><td>{md(p)}</td><td>{md(d)}</td><td>{md(sol)}</td><td><span class="b {STATUS_CLS[s]}">{E(s)}</span></td></tr>'
                     for n, t, p, d, sol, s in ISSUES)
sr, sd = stats["split_rows"], stats["split_docs"]
es = stats["evidence_status"]

PROPS = [
    ("Data asli TOR Komdigi", f"{stats['documents'] - stats['synthetic_docs']} TOR nyata 2025–2027, jadi model belajar format dan bahasa TOR sesungguhnya.", "dataset/inventory.csv"),
    ("Input sama dengan produksi", "Setiap baris lewat jalur yang sama: tor_extract, Top-5, Presidio, adapter, build_messages.", "validator: PROMPT_NOT_FROM_BUILD_MESSAGES = 0"),
    ("Tidak bocor antar split", "Split per base_doc_id, pasangan 2026↔2027 dikelompokkan, sintetis hanya di train.", "pairing_review.csv, validator BASE_LEAK = 0"),
    ("Sintetis untuk kasus langka", f"{stats['synthetic_docs']} TOR dari 11 skenario: section hilang, jadwal rusak, RO tanpa lokasi, K1–K3 positif/negatif. Fakta tambahan ditandai fiktif.", "synthetic_meta.jsonl"),
    ("Jawaban bisa diverifikasi", "Setiap kutipan wajib ada persis di evidence, jadi model dilatih mengutip, bukan mengarang.", f"{stats['rows']} baris lolos verify"),
    ("Aman privasi", "NIP asli di 98 dokumen dimasking, Presidio recall 100%, validator cek ulang PII.", "presidio_report.md"),
    ("Pas untuk LoRA Qwen2.5-3B", f"{sr['train']} baris train, prompt rata-rata ±7.600 karakter, muat di Colab L4.", "train.jsonl"),
]

SYS1, SYS2 = te.SYSTEM_S1, te.SYSTEM_S2
anat = [("system", "SYSTEM_S1 / SYSTEM_S2 (+ REFERENCE_RULE)"), ("REVIEW", "document_id"), ("KRITERIA", "ID + pertanyaan"),
        ("RUBRIK", "RUBRIC[item]"), ("EVIDENCE", '<evidence id="TOR1" sumber="section">…</evidence> ×5 (+REF)'), ("Penutup", "Jawab JSON saja.")]
# ---------- pipeline dataset & LoRA (zig-zag) ----------
syn_ex = next(m for m in meta if m["scenario"] == "k2_positive")
row_ex = rows[f"{DOC}::GEN-II.B.1-WHEN"]
inp_ex = inputs[f"{DOC}::GEN-II.B.1-WHEN"]
ev0 = inp_ex["evidence"][0]
inv_ex = next(r for r in inv if r["status"] == "accepted")
inv_ex = {k: inv_ex[k] for k in ("ro_code", "year", "base_doc_id", "pages", "status")}
ZZ = [
    ("data", "TOR dari Drive", f"{len(inv)} baris inventaris → {sum(r['status']=='accepted' for r in inv)} TOR unik", code(inv_ex, "dataset/inventory.csv (1 baris)")),
    ("data", "Ekstraksi + dedup", "PDF jadi section; duplikat SHA-256 / Jaccard ≥0,95 dibuang", code(chunk, f"dataset/extracted/{DOC}.json")),
    ("data", "Split per dokumen", f"{sd['train']-stats['synthetic_docs']}+{stats['synthetic_docs']} / {sd['val']} / {sd['test']} dokumen (per base_doc_id)", code({"train_asli": sd['train']-stats['synthetic_docs'], "train_sintetis": stats['synthetic_docs'], "val": sd['val'], "test": sd['test']}, "dataset/split.json (diringkas)")),
    ("data", "Data sintetis", f"{stats['synthetic_docs']} TOR dari 11 skenario, sumber hanya train", code(syn_ex, "dataset/synthetic_meta.jsonl (1 baris)")),
    ("data", "Top-5 + Presidio + adapter", f"Evidence OK {es['OK']:,} · PARTIAL {es['PARTIAL']} · kosong {es['EVIDENCE_NOT_RETRIEVED']}", code({"item": inp_ex["item"], "evidence_status": inp_ex["evidence_status"], "evidence[0]": {"evidence_id": ev0["evidence_id"], "source": ev0["source"], "text": cut(ev0["text"], 200)}}, "dataset/inputs.jsonl (dipotong)")),
    ("model", "Model guru", " · ".join(f"{k} {v:,}" for k, v in stats["teacher_models"].items()), code(case_output(row_ex["id"]), "jawaban guru, tor_screening.v1.jsonl")),
    ("data", "Pemeriksaan kualitas", "verify kutipan 100% lolos; NIP dan email 100%, nama ≥95% (hasil: 100%); validator 0 pelanggaran", code("\n".join(l for l in presidio.splitlines() if l.startswith("|")), "dataset/presidio_report.md")),
    ("human", "Review manusia", f"35 TOR val/test ({sr['val']+sr['test']} pertanyaan) jadi golden. Status: rencana", code({"id": row_ex["id"], "label_guru": row_ex["label"], "label_manusia": "…", "alasan": "…"}, "(contoh ilustrasi, form review)")),
    ("data", "JSONL messages", f"{stats['rows']:,} baris ({stats['documents']} × 11)", code(train_line, "dataset/train.jsonl (1 baris, dipotong)")),
    ("model", "Pelatihan LoRA", f"Qwen2.5-3B-Instruct, {sr['train']:,} baris train, Colab L4. Status: rencana", code({"base": "Qwen2.5-3B-Instruct", "train": "dataset/train.jsonl", "val": "dataset/val.jsonl", "catatan": "bobot kelas untuk 9 pertanyaan minoritas <30%"}, "(contoh ilustrasi, konfigurasi)")),
    ("human", "Evaluasi test golden", f"{sr['test']} baris test ({sd['test']} TOR) dibanding baseline v7", code({"metrik": ["akurasi per item", "lolos verify", "cocok manusia"], "baseline": "v7: verify 10/11, manusia 5/7"}, "(contoh ilustrasi)")),
    ("data", "Deploy atau perbaiki data", "Kalau LoRA lebih buruk dari baseline, kembali ke tahap data (sintetis/ekstraksi)", '<p class="note">↺ kembali ke kotak 2–4</p>'),
]
zz_html = "".join(f'<li class="zz {k}"><span class="dot">{n}</span><div class="sbody"><h3>{E(t)}</h3><p class="goal">{E(d)}</p><details><summary>Contoh</summary>{ex}</details></div></li>'
                  for n, (k, t, d, ex) in enumerate(ZZ, 1))
FIELDS = [("id", "document_id::item, kunci unik"), ("document_id", "TOR (asli atau SYNxxx)"), ("base_doc_id", "kelompok anti-bocor split"),
          ("split", "train / val / test"), ("screening", "S1 / S2"), ("item", "salah satu dari 11 pertanyaan"), ("label", "PASS/NOT_PASS atau MATCH/NOT_MATCH"),
          ("synthetic", "true bila sintetis"), ("scenario", "skenario sintetis atau null"), ("source_doc_id", "TOR asal sintetis"),
          ("evidence_status", "OK / PARTIAL / EVIDENCE_NOT_RETRIEVED"), ("teacher_model", "model guru"), ("messages", "[system, user, assistant] untuk SFT")]
def short(v):
    return cut(json.dumps(v, ensure_ascii=False), 90)
field_rows = "".join(f"<tr><td><code>{k}</code></td><td>{E(d)}</td><td><code>{E(safe(short(row_ex[k] if k != 'messages' else [m['role'] for m in row_ex['messages']])))}</code></td></tr>" for k, d in FIELDS)


tok_rows = "".join(f'<tr><td>{E(SHORT.get(k, k))}</td><td>{v["input_mean"]:,}</td><td>{v["input_median"]:,}</td><td>{v["input_p95"]:,}</td><td>{v["input_max"]:,}</td><td>{v["output_mean"]}</td><td>{v["output_max"]}</td></tr>'
                   for k, v in sorted(TI.items(), key=lambda kv: (kv[0] == "ALL", list(ITEMS).index(kv[0]) if kv[0] in ITEMS else 99)))
over_list = ", ".join(f"<code>{E(SHORT.get(i.split('::')[1], i))}</code> {t:,}" for i, t in tok["over_8192"])

FT = tok["full_tor"]; AL = TI["ALL"]
ft_top = "".join(f'<tr><td><code>{E(r["document_id"])}</code></td><td>{r["tokens"]:,}</td><td>{r["chars"]:,}</td><td>{r["sections"]}</td></tr>' for r in FT["top5"])

page = f'''<!doctype html><html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pipeline Screening TOR (S1 + S2)</title><style>
:root{{--bg:#f7f7f5;--fg:#1d1d1b;--mut:#6b6b66;--card:#fff;--line:#e3e2dd;--ok:#1f7a4d;--okb:#e3f3ea;--no:#b3261e;--nob:#fbe7e5;--na:#6b6b66;--nab:#eceae5;--warn:#8a5a00;--warnb:#fbf0d9;--acc:#2c5bd8;--code:#f1f0ec}}
@media(prefers-color-scheme:dark){{:root{{--bg:#151514;--fg:#ecebe6;--mut:#9c9b95;--card:#1e1e1c;--line:#33322f;--ok:#6fd39e;--okb:#183526;--no:#ff8a80;--nob:#3d1d1a;--na:#a9a8a2;--nab:#2b2a27;--warn:#f3c26b;--warnb:#3a2e14;--acc:#8fb0ff;--code:#252523}}}}
*{{box-sizing:border-box}}body{{margin:0;font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--bg);color:var(--fg)}}
nav{{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line);display:flex;gap:4px;overflow-x:auto;padding:8px 12px}}
nav a{{white-space:nowrap;padding:4px 10px;border-radius:6px;color:var(--fg);text-decoration:none;font-size:13px}}nav a:hover{{background:var(--nab)}}
main{{max-width:1100px;margin:auto;padding:16px}}h1{{font-size:26px;margin:16px 0 4px}}h2{{margin:40px 0 8px;font-size:21px;scroll-margin-top:56px}}
h3{{margin:0 0 6px;font-size:16px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}}.lead{{color:var(--mut);margin:0 0 16px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin:12px 0;scroll-margin-top:56px;min-width:0}}
.num{{display:inline-grid;place-items:center;width:24px;height:24px;border-radius:50%;background:var(--acc);color:var(--card);font-size:12px}}
.grid{{display:grid;gap:12px;grid-template-columns:repeat(auto-fill,minmax(160px,1fr))}}.grid2{{display:grid;gap:12px;grid-template-columns:repeat(auto-fill,minmax(300px,1fr))}}
.stat{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px}}.stat b{{display:block;font-size:24px;font-variant-numeric:tabular-nums}}.stat span{{color:var(--mut);font-size:13px}}
pre{{background:var(--code);border-radius:8px;padding:10px;overflow:auto;max-height:420px;font-size:12.5px;margin:6px 0}}code{{font-family:ui-monospace,Menlo,monospace;font-size:.92em}}
.src{{font-size:12px;color:var(--mut);margin-top:8px}}.note{{color:var(--mut);font-size:13px}}
.b{{display:inline-block;padding:1px 8px;border-radius:99px;font-size:12px;font-weight:600}}.ok{{background:var(--okb);color:var(--ok)}}.no{{background:var(--nob);color:var(--no)}}.na{{background:var(--nab);color:var(--na)}}.warn{{background:var(--warnb);color:var(--warn)}}
.flow{{overflow-x:auto;padding:4px 0}}.flow svg{{display:block}}.flow rect{{fill:var(--card);stroke:var(--c);stroke-width:2}}.flow a:hover rect{{fill:var(--nab)}}.flow text{{fill:var(--fg);font-size:12px}}.ar{{stroke:var(--mut);stroke-width:1.5;fill:none}}.ah{{fill:var(--mut)}}
.pl{{border-left:4px solid var(--c);}}
.tabs{{display:flex;gap:4px;margin:8px 0}}.tabs button,.filter button{{font:inherit;font-size:13px;border:1px solid var(--line);background:transparent;color:var(--fg);padding:4px 10px;border-radius:6px;cursor:pointer}}
.tabs button.on,.filter button.on{{background:var(--fg);color:var(--bg)}}
.issues{{margin-top:8px;font-size:13px;display:flex;flex-wrap:wrap;gap:6px;align-items:center}}.chip{{text-decoration:none;padding:2px 8px;border-radius:6px;font-size:12px}}
.tw{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;font-size:13.5px}}th,td{{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}}th{{color:var(--mut);font-weight:600}}
tr:target{{background:var(--warnb)}}.ba{{display:grid;gap:8px;grid-template-columns:1fr 1fr}}@media(max-width:600px){{.ba{{grid-template-columns:1fr}}}}
dl{{display:grid;grid-template-columns:110px 1fr;gap:4px 10px;font-size:13.5px;margin:8px 0}}dt{{color:var(--mut)}}dd{{margin:0}}@media(max-width:600px){{dl{{grid-template-columns:1fr}}}}
.qq{{font-weight:500}}details summary{{cursor:pointer;font-size:13.5px;color:var(--acc);margin-top:6px}}
.bar{{display:grid;grid-template-columns:70px 1fr;gap:8px;align-items:center;margin:4px 0;font-size:13px}}.bt{{display:flex;height:22px;border-radius:6px;overflow:hidden}}.bt i{{font-style:normal;font-size:11px;display:grid;place-items:center;min-width:0}}
.funnel{{display:flex;flex-wrap:wrap;gap:6px;align-items:center}}.funnel span{{background:var(--nab);padding:6px 10px;border-radius:8px}}.funnel em{{color:var(--mut);font-style:normal}}
.anat div{{display:grid;grid-template-columns:90px 1fr;gap:8px;padding:6px 0;border-bottom:1px dashed var(--line);font-size:13.5px}}.anat b{{color:var(--acc)}}
.filter{{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}}
.timeline{{list-style:none;padding:0;margin:16px 0;position:relative}}.timeline:before{{content:"";position:absolute;left:15px;top:8px;bottom:8px;width:2px;background:var(--line)}}
.step{{display:grid;grid-template-columns:32px 1fr;gap:14px;margin:0 0 18px;scroll-margin-top:56px}}.dot{{position:relative;z-index:1;width:32px;height:32px;border-radius:50%;background:var(--acc);color:var(--card);display:grid;place-items:center;font-size:13px;font-weight:600}}
.sbody{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;min-width:0}}.goal{{color:var(--mut);margin:0 0 10px}}
.io{{display:grid;grid-template-columns:1fr auto 1fr auto 1fr;gap:8px;align-items:stretch;font-size:13.5px}}.io>div{{background:var(--bg);border-radius:8px;padding:8px 10px}}.io small{{display:block;color:var(--acc);font-weight:600;font-size:11px;text-transform:uppercase;letter-spacing:.04em;margin-bottom:2px}}.arr{{align-self:center;color:var(--mut)}}
@media(max-width:700px){{.io{{grid-template-columns:1fr}}.arr{{transform:rotate(90deg);justify-self:center}}}}
body{{font-size:15.5px}}main{{max-width:980px}}h2{{margin-top:56px;padding-top:8px;border-top:1px solid var(--line)}}
.zigzag{{list-style:none;padding:0;display:grid;grid-template-columns:1fr 1fr;gap:14px 40px;counter-reset:z}}
.zz{{display:grid;grid-template-columns:32px 1fr;gap:10px;align-items:start}}.zz:nth-child(4n+3),.zz:nth-child(4n+4){{direction:rtl}}.zz>*{{direction:ltr}}
.zz.model .dot{{background:#7c4dff}}.zz.model .sbody{{border-color:#7c4dff}}.zz.human .dot{{background:var(--ok)}}.zz.human .sbody{{border-color:var(--ok)}}
@media(max-width:700px){{.zigzag{{grid-template-columns:1fr}}.zz{{direction:ltr!important}}}}
</style></head><body>
<nav><a href="#ringkas">Ringkasan</a><a href="#pipeline">3 Pipeline</a><a href="#tahap">14 Tahap</a><a href="#query">Prompt per Query</a><a href="#dataset">Dataset</a><a href="#proposisi">Kenapa dataset ini</a><a href="#lora">Dataset &amp; LoRA</a><a href="#hasil">Hasil Analisis</a><a href="#masalah">Masalah &amp; Solusi</a></nav>
<main>
<h1 id="ringkas">Pipeline Screening TOR</h1><p class="lead">Dari PDF TOR sampai status S1 dan kategori S2, plus dataset 2.200 baris untuk LoRA. Semua contoh dimasking.</p>
<div class="grid"><div class="stat"><b>8 → 3</b><span>S1: pertanyaan → output</span></div><div class="stat"><b>3 + 1</b><span>S2: K1–K3 LLM + aturan K4</span></div>
<div class="stat"><b>Top-5</b><span>evidence per pertanyaan</span></div><div class="stat"><b>{stats["rows"]:,}</b><span>baris dataset ({stats["documents"]} TOR)</span></div>
<div class="stat"><b>10/11</b><span>v7 lolos verifier</span></div><div class="stat"><b>5/7</b><span>v7 cocok dengan manusia</span></div></div>

<h2 id="pipeline">Tiga pipeline</h2>
<div class="card pl" style="--c:#2c5bd8"><h3>1. Pipeline User Prompt</h3>
{flow(["PDF TOR", "Ekstraksi", "Chunking", "Top-5", "Presidio", "Adapter", "build_messages"], "#2c5bd8", "t", {0: "#t1", 1: "#t2", 2: "#t3", 3: "#t4", 4: "#t6", 5: "#t5", 6: "#t7"})}
<p>Anatomi <code>messages</code> yang dikirim ke model:</p><div class="anat">{"".join(f"<div><b>{E(a)}</b><span>{md(b)}</span></div>" for a, b in anat)}</div></div>
<div class="card pl" style="--c:#1f7a4d"><h3>2. Pipeline Screening 1: 8 pertanyaan → 3 output</h3>
{flow(["II.A.1", "WHAT", "WHY", "WHO", "WHEN", "WHERE", "HOW", "II.B.2"], "#1f7a4d", "q", {i: f"#q-{SHORT[q]}" for i, q in enumerate(te.S1_QUESTIONS)})}
<p>Tiap pertanyaan: Top-5 → Qwen → repair → verify. Lalu: <b>II.A.1</b> langsung, <b>II.B.1</b> PASS hanya bila 6 aspek 5W+1H PASS, <b>II.B.2</b> langsung.</p></div>
<div class="card pl" style="--c:#8a5a00"><h3>3. Pipeline Screening 2: 3 pertanyaan LLM + 1 aturan</h3>
{flow(["K1", "K2", "K3", "K4 (aturan)"], "#8a5a00", "q", {0: "#q-K1", 1: "#q-K2", 2: "#q-K3", 3: "#q-K4"})}
<p>K1–K3 dinilai LLM dengan evidence TOR + REF definisi Kepmen. K4 dipakai bila K1–K3 semua NOT_MATCH. <span class="b warn">K4 belum final</span></p></div>

<h2 id="tahap">14 tahap</h2>
{flow([s[0].replace(" + ", "\n+ ").replace("Format retrieval", "Format\nretrieval").replace("Human-in-the-loop", "Human-in-\nthe-loop").replace("Inferensi Qwen2.5-3B", "Inferensi\nQwen2.5-3B").replace("Pipeline dataset", "Pipeline\ndataset").replace("Hasil analisis", "Hasil\nanalisis").replace("Sumber dokumen", "Sumber\ndokumen").replace("Ekstraksi PDF", "Ekstraksi\nPDF").replace("Chunking per section", "Chunking") for s in STAGES], "#6b6b66", "t")}
<ol class="timeline">{"".join(stage_html)}</ol>

<h2 id="query">Prompt per query</h2><p class="lead">12 kartu: 8 S1, 3 S2, 1 aturan K4. Contoh dari dokumen <code>{DOC}</code> (train). Input dipotong 300 karakter per evidence.</p>
<div class="filter" data-for="q"><button class="on" data-f="all">Semua</button><button data-f="S1">S1</button><button data-f="S2">S2</button></div>
<div class="grid2">{"".join(query_cards)}</div>
<details class="card" id="sys-s1"><summary>SYSTEM_S1 lengkap</summary>{code(SYS1)}{code(te.REFERENCE_RULE, "REFERENCE_RULE")}</details>
<details class="card" id="sys-s2"><summary>SYSTEM_S2 lengkap</summary>{code(SYS2)}</details>

<h2 id="dataset">Dataset overview</h2><p class="lead">Angka dari <code>dataset/stats.json</code>.</p>
<div class="grid"><div class="stat"><b>{stats["documents"]}</b><span>dokumen ({stats["documents"] - stats["synthetic_docs"]} asli + {stats["synthetic_docs"]} sintetis)</span></div>
<div class="stat"><b>{stats["rows"]:,}</b><span>baris, 11 per dokumen</span></div><div class="stat"><b>{sr["train"]:,}</b><span>train ({sd["train"]} dok)</span></div>
<div class="stat"><b>{sr["val"]}</b><span>val ({sd["val"]} dok)</span></div><div class="stat"><b>{sr["test"]}</b><span>test ({sd["test"]} dok)</span></div><div class="stat"><b>0</b><span>pelanggaran validator</span></div></div>
<div class="card"><h3>Corong inventaris</h3><div class="funnel"><span>241 PDF</span><em>→ buang 71 duplikat →</em><span>171 TOR unik</span><em>→</em><span>155 base_doc_id</span><em>→ split per base →</em><span>165 / 15 / 20 dokumen</span></div>
<p class="note">Duplikat: SHA-256 sama atau shingle 5 kata Jaccard ≥0,95. <code>DCA.002</code> berisi 2 TOR dan dipisah.</p></div>
<div class="grid2"><div class="card"><h3>Sebaran label train</h3><p class="note">Hijau PASS/MATCH, merah NOT_PASS/NOT_MATCH. ⚠ = kelas minoritas &lt;30%.</p>{"".join(bars)}</div>
<div class="card"><h3>Skenario sintetis</h3><div class="tw"><table><tr><th>Skenario</th><th>Perubahan</th><th>Harapan</th><th>Dok</th></tr>{scen_rows}</table></div></div></div>
<div class="grid2"><div class="card"><h3>Kualitas evidence</h3><p>{badge("OK")} {es["OK"]:,} · <span class="b warn">PARTIAL</span> {es["PARTIAL"]} · <span class="b no">EVIDENCE_NOT_RETRIEVED</span> {es["EVIDENCE_NOT_RETRIEVED"]}</p>
<h3>Model guru</h3><p>{" · ".join(f"<code>{k}</code> {v:,}" for k, v in stats["teacher_models"].items())}. Semua lolos <code>verify</code>. {stats["conflicts"]} konflik dengan label skenario.</p></div>
<div class="card"><h3>Gerbang</h3><table><tr><td>G1</td><td>Inventaris dan dedup</td><td>{badge("PASS")}</td></tr><tr><td>G2</td><td>Audit jadwal 10 PDF, 0 bulan salah</td><td>{badge("PASS")}</td></tr>
<tr><td>G3</td><td>Presidio recall 100% (120 sampel palsu)</td><td>{badge("PASS")}</td></tr><tr><td>Validator</td><td>0 pelanggaran</td><td>{badge("PASS")}</td></tr></table></div></div>

<div class="card"><h3>Panjang TOR vs input per pertanyaan</h3><p class="note">Token Qwen2.5-3B. TOR penuh = semua section hasil ekstraksi dari {FT["n"]} TOR asli. Input per pertanyaan = prompt Top-5 di dataset.</p>
<div class="tw"><table><tr><th></th><th>Rata-rata</th><th>Median</th><th>p95</th><th>Terpanjang</th><th>Terpendek</th></tr>
<tr><td>TOR penuh</td><td>{FT["mean"]:,}</td><td>{FT["median"]:,}</td><td>{FT["p95"]:,}</td><td>{FT["max"]:,}</td><td>{FT["min"]:,}</td></tr>
<tr><td>Input per pertanyaan (Top-5)</td><td>{AL["input_mean"]:,}</td><td>{AL["input_median"]:,}</td><td>{AL["input_p95"]:,}</td><td>{AL["input_max"]:,}</td><td>–</td></tr></table></div>
<p class="note">{FT["over_8192"]} TOR di atas 8.192 token, {FT["over_16384"]} di atas 16.384. Inilah sebab TOR penuh cepat OOM di T4 16 GB; Top-5 memangkas input sekitar 2–3× pada median.</p>
<h3>5 TOR terpanjang</h3><div class="tw"><table><tr><th>Dokumen</th><th>Token</th><th>Karakter</th><th>Section</th></tr>{ft_top}</table></div></div>
<div class="card"><h3>Token input per pertanyaan (tokenizer Qwen2.5-3B-Instruct)</h3><p class="note">Dihitung dari <code>messages</code> [system, user] + template ChatML di semua {stats["rows"]:,} baris. Sumber: <code>dataset/token_stats.json</code>.</p>
<div class="tw"><table><tr><th>Item</th><th>Input rata-rata</th><th>Median</th><th>p95</th><th>Maks</th><th>Output rata-rata</th><th>Output maks</th></tr>{tok_rows}</table></div>
<p class="note">{tok["rows_over_8192"]} baris di atas 8.192 token total (perlu dipotong atau max_seq_length lebih besar): {over_list}. II.A.1 dan K1–K3 paling panjang karena membawa REF acuan.</p></div>
<h2 id="proposisi">Kenapa dataset ini</h2>
<div class="grid2">{"".join(f'<div class="card"><h3>{k}. {E(t)}</h3><p>{E(d)}</p><p class="src">Bukti: {E(b)}</p></div>' for k, (t, d, b) in enumerate(PROPS, 1))}</div>
<div class="card" style="border-color:var(--warn)"><h3>Keterbatasan</h3><p>Label dari model guru, belum golden. 9 dari 11 pertanyaan tidak seimbang. ±13% baris jadwal <code>jadwal tidak terbaca</code>. Top-5 masih BM25, belum retriever produksi.</p></div>

<h2 id="lora">Pipeline dataset &amp; LoRA</h2><p class="lead">Bukan urutan lurus: data asli dan sintetis masuk bersama, ada titik cek manusia, dan hasil evaluasi bisa memutar balik ke tahap data. <span class="b" style="background:#ece4fb;color:#6b3fc4">model</span> <span class="b ok">titik cek manusia</span></p>
<ol class="zigzag">{zz_html}</ol>
<div class="card"><h3>Isi dataset: <code>tor_screening.v1.jsonl</code></h3><p class="note">Satu baris = satu pertanyaan untuk satu TOR. Contoh nilai dari <code>{row_ex["id"]}</code>. File <code>train/val/test.jsonl</code> hanya berisi <code>messages</code>.</p>
<div class="tw"><table><tr><th>Field</th><th>Arti</th><th>Contoh</th></tr>{field_rows}</table></div></div>

<h2 id="hasil">Hasil analisis</h2>
<div class="grid"><div class="stat"><b>10/11</b><span>v7 lolos verifier</span></div><div class="stat"><b>5/7</b><span>model = manusia</span></div><div class="stat"><b>0/3</b><span>S2 v7 MATCH (v5: K2 MATCH)</span></div><div class="stat"><b>WHEN</b><span>kini mengutip jadwal</span></div></div>
<div class="card tw"><table><tr><th>Masalah</th><th>Penyebab</th><th>Rencana</th></tr>
<tr><td>II.A.1 beda dengan manusia</td><td>SBPI tidak masuk evidence</td><td>SBPI + 8 klaster PKPN sebagai REF (<a href="#m5">#5</a>)</td></tr>
<tr><td>WHERE beda dengan manusia</td><td>Chunk Dasar Hukum Yogyakarta tidak terambil</td><td>Bonus section (<a href="#m4">#4</a>)</td></tr>
<tr><td>WHAT tidak bisa dinilai</td><td>Form review default</td><td>Wajib alasan (<a href="#m12">#12</a>)</td></tr>
<tr><td>S2 tidak stabil</td><td>Contoh K1–K3 sedikit</td><td>Tambah contoh + review (<a href="#m10">#10</a>)</td></tr>
<tr><td>v8: tanda tangan bocor ke chunk risiko</td><td><code>Yogyakarta, Juni 2025</code> ikut chunk</td><td>Filter tanda tangan (<a href="#m2">#2</a>)</td></tr></table>
<p class="note">Angka v7. Perbarui setelah v8 dijalankan.</p></div>

<h2 id="masalah">Masalah &amp; solusi</h2>
<div class="grid">{"".join(f'<div class="stat"><b>{count.get(s, 0)}</b><span class="b {c}">{s}</span></div>' for s, c in STATUS_CLS.items())}</div>
<div class="filter" data-for="m"><button class="on" data-f="all">Semua</button>{"".join(f'<button data-f="{E(s)}">{E(s)}</button>' for s in STATUS_CLS)}
<select id="ft" aria-label="Filter tahap"><option value="all">Semua tahap</option>{"".join(f"<option>{E(t)}</option>" for t in dict.fromkeys(i[1] for i in ISSUES))}</select></div>
<div class="card tw"><table id="mt"><tr><th>No</th><th>Tahap</th><th>Masalah</th><th>Dampak</th><th>Solusi</th><th>Status</th></tr>{issue_rows}</table></div>
<p class="note">Dibuat oleh <code>06-docs/llm-pipeline/build_pipeline_overview.py</code>.</p>
</main><script>
document.querySelectorAll('.card').forEach(c=>c.querySelectorAll('.tabs button').forEach(b=>b.onclick=()=>{{
 c.querySelectorAll('.tabs button').forEach(x=>x.classList.toggle('on',x===b));
 c.querySelectorAll('.pane').forEach(p=>p.hidden=p.dataset.p!==b.dataset.t)}}));
document.querySelectorAll('.filter[data-for=q] button').forEach(b=>b.onclick=()=>{{
 b.parentNode.querySelectorAll('button').forEach(x=>x.classList.toggle('on',x===b));
 document.querySelectorAll('.q').forEach(q=>q.hidden=b.dataset.f!=='all'&&q.dataset.s!==b.dataset.f)}});
let fs='all';const ft=document.getElementById('ft');
function fm(){{document.querySelectorAll('#mt tr[data-status]').forEach(r=>r.hidden=(fs!=='all'&&r.dataset.status!==fs)||(ft.value!=='all'&&r.dataset.tahap!==ft.value))}}
document.querySelectorAll('.filter[data-for=m] button').forEach(b=>b.onclick=()=>{{b.parentNode.querySelectorAll('button').forEach(x=>x.classList.toggle('on',x===b));fs=b.dataset.f;fm()}});ft.onchange=fm;
</script></body></html>'''

(HERE / "pipeline-overview.html").write_text(page, encoding="utf-8")
print("ok", len(page))
