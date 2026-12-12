"""Inti pipeline v4. Bagian atas = prompt, pembersih, penanda tabel, verifier (asal notebook AITF_LLM_v3 cell 2).
v8.3 (2026-11-21, keputusan Radis): bukti tidak dibatasi 3, rubrik kasus samar diperketat (WHO umum tetap PASS), II.A.1 cukup satu acuan.
Bagian bawah: input format checklist, jendela B, penilai per jendela + operator logika (versi sederhana, dok. 21 §9)."""
import json, re

S1 = ["GEN-II.A.1", *[f"GEN-II.B.1-{a}" for a in ("WHAT", "WHY", "WHO", "WHEN", "WHERE", "HOW")], "GEN-II.B.2"]
S2 = ["KAT-K1", "KAT-K2", "KAT-K3", "KAT-K4"]
CLASSES = {"S1": ("PASS", "NOT_PASS"), "S2": ("MATCH", "NOT_MATCH")}
Q = {  # id: (pertanyaan, rubrik)
 "GEN-II.A.1": ("Apakah RO memiliki keterkaitan dengan PKPN, prioritas nasional, Renstra, serta arahan atau direktif Presiden (rapat terbatas, risalah sidang kabinet) dan arahan atau keputusan Menteri?",
                "TOR, biasanya di Latar Belakang - Gambaran Umum, menunjukkan keterkaitan RO dengan PKPN, prioritas nasional, Renstra, direktif Presiden, atau direktif Menteri. Cukup satu keterkaitan yang spesifik (menyebut nama klaster PKPN, nomor atau nama PN, sasaran atau indikator Renstra, atau Inpres/Perpres/Keputusan Menteri tertentu); tidak harus semuanya. Kalimat umum seperti mendukung pembangunan nasional belum cukup. RPJMN dan RKP bukan syarat penilaian."),
 "GEN-II.B.1-WHAT": ("Apakah TOR menjelaskan apa Rincian Output (RO) yang akan dihasilkan?", "PASS bila cover atau Latar Belakang - Gambaran Umum menyebut keluaran RO yang konkret: apa yang dihasilkan (barang, layanan, dokumen, atau kegiatan) beserta volumenya bila ada. Nama RO yang umum saja, misalnya Layanan Pendukung, tanpa penjelasan keluaran belum cukup."),
 "GEN-II.B.1-WHY": ("Apakah TOR menjelaskan mengapa RO perlu dilaksanakan?", "PASS bila Latar Belakang - Dasar Hukum atau Gambaran Umum menjelaskan alasan atau kebutuhan RO, misalnya masalah, kondisi, data, atau mandat yang ditangani. Daftar peraturan saja tanpa alasan kebutuhan belum cukup."),
 "GEN-II.B.1-WHO": ("Apakah TOR menjelaskan siapa penerima manfaat RO?", "PASS bila bagian Penerima Manfaat menyebut pihak yang menerima manfaat. Penerima yang luas, misalnya masyarakat umum, tetap dihitung."),
 "GEN-II.B.1-WHEN": ("Apakah TOR menjelaskan kapan RO dilaksanakan?", "PASS bila Strategi Pencapaian Keluaran (tahapan dan waktu pelaksanaan), Kurun Waktu Pencapaian Keluaran, atau tabel jadwal menyebut waktu pelaksanaan: bulan, triwulan, tanggal, atau jadwal per tahap. Hanya menyebut tahun anggaran, sepanjang tahun, atau sesuai kebutuhan belum cukup."),
 "GEN-II.B.1-WHERE": ("Di mana RO dilaksanakan atau berdampak, baik disebut langsung maupun dapat disimpulkan dari isi TOR?",
                      "PASS bila TOR menyebut lokasi pelaksanaan, atau lokasi dan cakupan dapat disimpulkan dari isi TOR secara keseluruhan, misalnya unit kerja pelaksana, wilayah sasaran, atau dampak nasional (Indonesia). Sebut lokasi atau cakupan yang disimpulkan di reasoning. NOT_PASS hanya bila tempat dan cakupan pelaksanaan sama sekali tidak dapat ditentukan."),
 "GEN-II.B.1-HOW": ("Apakah TOR menjelaskan bagaimana RO dilaksanakan?", "PASS bila Strategi Pencapaian Keluaran atau Metode Pelaksanaan menjelaskan cara pelaksanaan yang konkret: kontraktual atau swakelola, jenis pengadaan, atau tahapan kerja. Kalimat bahwa cara pelaksanaan akan dijabarkan kemudian atau mengikuti ketentuan belum cukup."),
 "GEN-II.B.2": ("Apakah ada penjelasan manajemen risiko program berupa identifikasi risiko, kejadian, kondisi, atau faktor yang berpotensi memengaruhi pencapaian output, beserta strategi mitigasi, penilaian risiko, dan indikasi risiko?",
                "TOR, umumnya di sub bab Manajemen Risiko, menjelaskan kejadian atau faktor risiko beserta strategi mitigasinya."),
 "KAT-K1": ("Apakah RO merupakan RO wajib dan mengikat, seperti arahan atau prioritas Presiden, belanja operasional dasar (gaji dan tunjangan, operasional dan pemeliharaan kantor), layanan inti PNBP, layanan publik esensial, atau Operational Maintenance (OM)?",
            "MATCH hanya bila TOR menunjukkan RO wajib dan mengikat: arahan atau prioritas Presiden, belanja operasional dasar, layanan inti PNBP, layanan publik esensial, atau Operational Maintenance."),
 "KAT-K2": ("Apakah RO merupakan prioritas Menteri atau pengembangan layanan publik esensial, pendukung PNBP, kontrak multiyears atau tahun jamak, atau amanat Instruksi Presiden (Inpres) atau Peraturan Presiden (Perpres)?",
            "MATCH hanya bila TOR menunjukkan prioritas Menteri yang ditetapkan resmi, pengembangan layanan publik esensial, pendukung PNBP, kontrak tahun jamak, atau amanat Inpres atau Perpres yang khusus untuk RO ini."),
 "KAT-K3": ("Apakah RO mendukung prioritas Presiden secara tidak langsung, atau terkait Renstra namun tidak memenuhi kriteria Kategori 1 maupun Kategori 2, atau merupakan layanan dukungan manajemen?",
            "MATCH hanya bila TOR menunjukkan dukungan tidak langsung pada prioritas Presiden, keterkaitan dengan Renstra, atau layanan dukungan manajemen."),
 "KAT-K4": ("Apakah RO tidak terkait dengan prioritas nasional, tugas dan fungsi Satuan Kerja (Satker), maupun kinerja strategis kementerian?",
            "MATCH hanya bila TOR tidak menunjukkan keterkaitan dengan prioritas nasional, tugas dan fungsi Satker, maupun kinerja strategis kementerian."),
}
BUKTI = """bukti: semua temuan yang relevan dengan rubrik, boleh lebih dari tiga, tanpa mengulang temuan yang sama. Tiap temuan berisi evidence_id, bagian (salin persis nilai atribut sumber evidence itu), dan isi (ringkasan satu kalimat).
Angka, tanggal, bulan, dan tahun di isi harus sama dengan evidence. Jangan menambahkan informasi yang tidak ada di evidence."""
TABLE_RULE = """
Evidence dengan jenis="tabel" berisi tabel. Baris pertama menyebut kolom, lalu setiap baris tabel ditulis sebagai Kolom: nilai; Kolom: nilai. Tabel jadwal ditulis per kegiatan dengan bulan pelaksanaannya."""
SYSTEM_S1 = """Anda asisten reviu TOR pemerintah. Nilai satu kriteria hanya berdasarkan evidence.
Jawab satu objek JSON berbahasa Indonesia tanpa teks lain, dengan urutan kunci bukti, reasoning, status, recommendation.
""" + BUKTI + """
Bila tidak ada bukti yang memenuhi rubrik, isi bukti dengan bagian yang kurang atau [], lalu jelaskan di reasoning.
reasoning: hubungkan bukti dengan rubrik. Jelaskan isi TOR, bukan proses penilaian.
status: PASS atau NOT_PASS. Teks yang hanya berkaitan secara umum belum memenuhi kriteria. PASS wajib punya bukti TOR.
recommendation: perbaikan konkret untuk TOR ini dan bagian yang perlu ditambah atau diubah. Bila PASS, isi "-".
Bentuk jawaban: {"bukti":[...],"reasoning":"...","status":"PASS atau NOT_PASS","recommendation":"..."}"""
SYSTEM_S2 = """Anda asisten kategorisasi Rincian Output. Nilai satu kategori hanya berdasarkan evidence.
Evidence REF adalah definisi kategori. Evidence TOR adalah bukti tentang RO.
Jawab satu objek JSON berbahasa Indonesia tanpa teks lain, dengan urutan kunci bukti, reasoning, status, recommendation.
""" + BUKTI + """
bukti hanya boleh dari evidence TOR. Pada NOT_MATCH, bukti boleh [].
reasoning: jelaskan ciri kategori yang ada atau tidak ada di TOR.
status: MATCH atau NOT_MATCH. Jawab NOT_MATCH bila TOR tidak menyebut secara jelas ciri kategori yang ditanyakan.
Manfaat umum, gambaran umum, tabel risiko, dan daftar peraturan umum belum cukup untuk MATCH. MATCH wajib punya bukti TOR.
recommendation: isi "-".
Bentuk jawaban: {"bukti":[...],"reasoning":"...","status":"MATCH atau NOT_MATCH","recommendation":"-"}"""
REFERENCE_RULE = """
Evidence REF adalah acuan. Bila isi TOR bertentangan dengan acuan, tulis bukti dari TOR dan REF, jelaskan pertentangannya di reasoning, dan beri status NOT_PASS."""
FEWSHOT = """
Contoh jawaban untuk kriteria waktu:
{"bukti":[{"evidence_id":"TOR2","bagian":"G. Timeline","isi":"Pengadaan Februari, kontrak Maret sampai November 2026"}],"reasoning":"Tabel jadwal menyebut bulan tiap tahap, sesuai rubrik.","status":"PASS","recommendation":"-"}"""
FOOTER = [r"Catatan\s*:?\s*-?\s*UU\s*ITE.*?diterbitkan\s+(?:\S+/)?BSrE(?:\s*\[MASKED DATA\])*",
          r"Catatan\s*:?\s*-?\s*UU\s*ITE.*?(?:alat\s+bukti\s+hukum\s+yang\s+sah\.?\"?|$)",
          r"(?:Informasi\s+)?Elektronik\s+dan/atau\s+Dokumen\s+Elektronik.*?alat\s+bukti\s+hukum\s+yang\s+sah\.?\"?",
          r"-?\s*(?:Dokumen\s+ini\s+telah\s+)?ditandatangani\s+secara\s+elektronik\s+menggunakan\s+sertifikat\s+elektronik\s+yang\s+diterbitkan\s+(?:\S+/)?BSrE(?:\s*\[MASKED DATA\])*"]

def clean(text, footer=True):
    text = text.replace("\xad", "")
    text = re.sub(r"\[M\s*A\s*S\s*K\s*E\s*D\s*([^\]]*)\]", lambda m: "[MASKED " + re.sub(r"\s+", "", m.group(1)) + "]", text)  # A6
    if footer:
        for p in FOOTER:
            text = re.sub(p, " ", text, flags=re.I | re.S)
    return re.sub(r"[ \t]{2,}", " ", text).strip()


def table_cols(text):
    row = next((l for l in text.split("\n") if re.search(r"^[^:;\n]{1,60}: .*;", l)), "")
    return re.findall(r"(?:^|; )([^:;]{1,60}): ", row)

def parse_json(text):
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    a, b = text.find("{"), text.rfind("}")
    try:
        out = json.loads(text[a:b + 1]) if 0 <= a < b else None
    except json.JSONDecodeError:
        return None
    return out if isinstance(out, dict) else None


MONTHS = ("januari", "februari", "maret", "april", "mei", "juni", "juli", "agustus", "september", "oktober", "november", "desember")
compact = lambda t: re.sub(r"\s+", "", str(t)).casefold()
nums = lambda t: {re.sub(r"[.,]", "", n) for n in re.findall(r"\d[\d.,]*\d|\d", str(t)) + re.findall(r"\d[\d.,]*\d|\d", re.sub(r"\s+", "", str(t)))}
months = lambda t: {m for m in MONTHS if re.search(rf"\b{m}\b", str(t).casefold())}


def bukti_errors(item, b, by_id):
    if not isinstance(b, dict):
        return ["INVALID_BUKTI"]
    e = by_id.get(b.get("evidence_id"))
    if e is None:
        return ["UNKNOWN_EVIDENCE_ID"]
    err, isi = [], str(b.get("isi") or "")
    if item.startswith("KAT-") and e["role"] != "TOR":
        err.append("WRONG_ROLE")
    if not isi.strip():
        err.append("EMPTY_BUKTI")
    bag, src = compact(b.get("bagian") or ""), compact(e["source"])
    if e["role"] == "TOR" and bag and bag not in src and src not in bag and bag not in compact(e["text"]):  # judul bab di dalam potongan diterima
        err.append("BAGIAN_MISMATCH")
    if nums(isi) - nums(e["text"]) or months(isi) - months(e["text"]):
        err.append("FACT_NOT_IN_EVIDENCE")
    return err


def verify(item, ans, evidence):
    """Jawaban v8: bukti, reasoning, status, recommendation. Mengembalikan daftar kesalahan."""
    if ans is None:
        return ["PARSE_FAILED"]
    if "reasoning" not in ans and "reason" in ans:
        ans["reasoning"] = ans.pop("reason")
    if ans.get("status") in ("PASS", "MATCH") and ans.get("recommendation", "-") != "-":
        ans["recommendation"] = "-"
    by_id, st = {e["evidence_id"]: e for e in evidence}, ans.get("status")
    err = [] if str(ans.get("reasoning", "")).strip() else ["MISSING_REASONING"]
    if st not in CLASSES["S1" if item.startswith("GEN-") else "S2"]:
        return err + ["INVALID_STATUS"]
    bukti = ans.get("bukti")
    if not isinstance(bukti, list):
        return err + ["MISSING_BUKTI"]
    for b in bukti:
        err += bukti_errors(item, b, by_id)
    if st in ("PASS", "MATCH") and not any(isinstance(b, dict) and by_id.get(b.get("evidence_id"), {}).get("role") == "TOR" for b in bukti):
        err.append("PASS_WITHOUT_BUKTI")
    if st == "NOT_PASS" and str(ans.get("recommendation", "")).strip() in ("", "-"):
        err.append("MISSING_RECOMMENDATION")
    return sorted(set(err))


def retry_note(item, ans, errors, evidence):
    by_id = {e["evidence_id"]: e for e in evidence}
    bad = [f"- {b.get('evidence_id')} ({', '.join(bukti_errors(item, b, by_id))}): {str(b.get('isi'))[:150]}"
           for b in (ans or {}).get("bukti") or [] if isinstance(b, dict) and bukti_errors(item, b, by_id)]
    return "\n".join(["Jawaban sebelumnya belum dapat diterima: " + ", ".join(errors) + ".", *bad,
                      "Evidence tersedia: " + "; ".join(f"{k} = {v['source']}" for k, v in by_id.items()) + ".",
                      "Angka, bulan, dan tahun di isi harus ada di evidence yang disebut. Jawab ulang dengan JSON lengkap."])


# ---------------------------------------------------------------------------------------------------------------
# Baru di v4: input format checklist, jendela B, penilai per jendela + operator logika
# ---------------------------------------------------------------------------------------------------------------
import glob, os

ITEMS = S1 + S2
BUTIR_FILES = ("II.A.1", "II.B.1", "II.B.2", "S2")
def load_doc(inp_dir, doc_id):
    """Baca 4 file checklist satu TOR -> {item: query}. Query: chunk_tor (bagian, jenis, ukuran, text), acuan, fallback."""
    out = {}
    for b in BUTIR_FILES:
        d = json.load(open(os.path.join(inp_dir, doc_id, f"checklist_{b}.json"), encoding="utf-8"))
        for q in d["hasil_per_chunk_tor"]:
            out[q["item"]] = q
    return out


def evidence_of(q, table=True):
    """Chunk TOR -> evidence TOR1..n (id global untuk semua jendela), acuan -> REF1..m."""
    tor, ref = [], []
    for i, c in enumerate(q["chunk_tor"], 1):
        text = clean(c["text"])
        if table and c["jenis"] == "tabel" and table_cols(text):
            text = "Kolom: " + " | ".join(table_cols(text)) + "\n" + text
        tor.append({"evidence_id": f"TOR{i}", "role": "TOR", "source": c["bagian"], "jenis": c["jenis"] if table else "teks",
                    "text": text, "ukuran": c["ukuran"]})
    for i, a in enumerate(q.get("acuan") or [], 1):  # v8.2: bagian dan halaman acuan ikut di evidence agar bisa dirujuk
        head = "\n".join(x for x in (f"Bagian: {a['bagian']}" if a.get("bagian") else "", f"Halaman: {a['halaman']}" if a.get("halaman") else "") if x)
        ref.append({"evidence_id": f"REF{i}", "role": "REFERENCE", "source": a["dokumen"], "jenis": "teks", "halaman": a.get("halaman") or "",
                    "text": (head + "\n" if head else "") + clean(a["text"])})
    return tor, ref


def windows(tor_ev, B):
    """Bagi evidence TOR berurutan ke jendela <= B token (ukuran chunk dari tokenizer Qwen2.5, sama untuk semua model)."""
    win, cur, n = [], [], 0
    for e in tor_ev:
        if cur and n + e["ukuran"] > B:
            win.append(cur); cur, n = [], 0
        cur.append(e); n += e["ukuran"]
    if cur:
        win.append(cur)
    return win


PROMPT_VERSI = "v8.3"  # v8.2 + bukti tanpa batas, rubrik samar diperketat, II.A.1 cukup satu (2026-11-21)
ACUAN_RULE_S1 = """
Bila acuan dipakai, sebut di reasoning nama dokumen acuan, bagian, dan halamannya, misalnya (Renstra Komdigi 2025-2029, Matriks Kinerja, hlm. 5). Bukti dari acuan memakai evidence_id REF dengan bagian "nama dokumen, bagian, hlm. N"."""
ACUAN_RULE_S2 = """
Evidence REF berisi definisi kategori atau dokumen acuan hasil retrieval. Bila acuan dipakai, sebut di reasoning nama dokumen, bagian, dan halamannya, misalnya (Perpres Nomor 83 Tahun 2025, Pasal 18, hlm. 7)."""
TANPA_TOR = "(Retrieval tidak menemukan bagian TOR untuk kriteria ini.)"


def _acuan_rule(s1, ref_ev):
    return "" if not ref_ev else (REFERENCE_RULE + ACUAN_RULE_S1 if s1 else ACUAN_RULE_S2)


def _blocks(ev):
    tag = lambda e: (f'<evidence id="{e["evidence_id"]}" sumber="{e["source"]}"' + (' jenis="tabel"' if e["jenis"] == "tabel" else "")
                     + (f' halaman="{e["halaman"]}"' if e.get("halaman") else "") + ">")
    return "\n\n".join(f"{tag(e)}\n{e['text']}\n</evidence>" for e in ev)


def _head(doc_id, item):
    return f"REVIEW {doc_id}\n\nKRITERIA {item}: {Q[item][0]}\nRUBRIK: {Q[item][1]}"


def msgs_penilai(doc_id, item, tor_ev, ref_ev, jendela=None):
    """jendela=(i, k) bila TOR dibagi ke k jendela: model diberi tahu bahwa bagian lain dinilai terpisah."""
    s1 = item.startswith("GEN-")
    system = (SYSTEM_S1 if s1 else SYSTEM_S2) + TABLE_RULE + _acuan_rule(s1, ref_ev)
    ev = _blocks(tor_ev + ref_ev) if tor_ev else TANPA_TOR + ("\n\n" + _blocks(ref_ev) if ref_ev else "")
    note = (f"\n\nJENDELA {jendela[0]} dari {jendela[1]}: evidence ini hanya sebagian TOR, bagian lain dinilai terpisah. "
            "Nilai hanya dari evidence di jendela ini; bila bukti tidak ada di sini, beri status negatif.") if jendela and jendela[1] > 1 else ""
    user = f"{_head(doc_id, item)}{note}\n\nEVIDENCE:\n\n{ev}\n\nJawab JSON saja."
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def plan(doc_id, q, B):
    """Rencana call satu pertanyaan: satu call penilai per jendela (versi sederhana, tanpa batas jumlah jendela)."""
    tor, ref = evidence_of(q)
    win = windows(tor, B) or [[]]  # tanpa bagian TOR: satu call penilai dengan TANPA_TOR
    return {"doc": doc_id, "item": q["item"], "tor": tor, "ref": ref, "win": win, "fallback": q["fallback"],
            "token_tor": sum(e["ukuran"] for e in tor)}


# Operator penggabung jendela: OR = satu jendela positif (lolos verifier) cukup; AND = semua jendela harus positif.
OPERATOR = {**{i: "OR" for i in S1}, "KAT-K1": "OR", "KAT-K2": "OR", "KAT-K3": "OR", "KAT-K4": "AND"}
POSITIF = ("PASS", "MATCH")


def gabung(item, hasil):
    """hasil: [(jawaban, kesalahan_verifier)] per jendela -> (jawaban akhir, kesalahan, tanda reviewer).
    Saringan: jawaban positif hanya dihitung bila lolos verifier. II.A.1 diberi tanda bila ada jendela yang menyebut pertentangan acuan."""
    if len(hasil) == 1:
        return hasil[0][0], hasil[0][1], []
    pos = [a for a, e in hasil if isinstance(a, dict) and a.get("status") in POSITIF and not e]
    neg = [a for a, e in hasil if isinstance(a, dict) and a.get("status") not in POSITIF]
    tanda = []
    ok = len(pos) == len(hasil) if OPERATOR[item] == "AND" else bool(pos)
    if ok:
        out = {**pos[0], "bukti": [b for a in pos for b in (a.get("bukti") or [])]}
        if item == "GEN-II.A.1" and any(re.search(r"bertentang|pertentang", str(a.get("reasoning", "")), re.I) for a in neg):
            tanda.append("cek reviewer: ada jendela yang menyebut pertentangan dengan acuan")
        return out, [], tanda
    if any(isinstance(a, dict) and a.get("status") in POSITIF for a, _ in hasil) and OPERATOR[item] == "OR":
        tanda.append("jawaban positif ditolak saringan bukti")
    src = neg[0] if neg else next((a for a, _ in hasil if isinstance(a, dict)), None)
    if src is None:
        return None, ["PARSE_FAILED"], tanda
    return {**src, "status": "NOT_PASS" if item.startswith("GEN-") else "NOT_MATCH"}, [], tanda


def first_match(status):
    """S2 berurutan: kategori pertama yang MATCH; semua NOT_MATCH -> None (perlu cek reviewer)."""
    for k in S2:
        if status.get(k) == "MATCH":
            return k[-2:]
    return None


# ---------------------------------------------------------------------------------------------------------------
# S2 satu call (2026-11-21, usulan A): semua kategori dalam satu prompt, ciri yang bisa diamati, kategori diputuskan kode
# ---------------------------------------------------------------------------------------------------------------
S2_CIRI = {
    "K1": "RO wajib dan mengikat: Operational Maintenance atau pemeliharaan rutin sarana yang sudah ada, belanja pegawai atau operasional dasar kantor, layanan inti PNBP, layanan publik esensial yang wajib terus berjalan, atau penugasan langsung lewat Inpres, Perpres, atau arahan Presiden.",
    "K2": "RO prioritas strategis: ditetapkan sebagai prioritas Menteri (Keputusan Menteri), kontrak tahun jamak (multiyears), pengembangan atau penguatan layanan publik esensial atau pendukung PNBP, atau amanat Perpres atau Inpres yang khusus untuk RO ini.",
    "K3": "RO strategis/diskresioner: terkait sasaran atau indikator Renstra Komdigi, layanan dukungan manajemen, atau mendukung prioritas Presiden secara tidak langsung, tanpa ciri K1 atau K2.",
}
BUKAN_CIRI = ("Bukan ciri kategori: daftar peraturan umum di Dasar Hukum (UU Keuangan Negara, UU APBN, PMK), sumber dana APBN atau DIPA, "
              "manfaat umum, dan kalimat umum seperti mendukung pembangunan nasional.")
SYSTEM_S2_SATU = ("""Anda asisten kategorisasi Rincian Output (RO). Tentukan ciri kategori yang benar-benar ditunjukkan TOR, hanya berdasarkan evidence.
Evidence REF adalah definisi kategori atau dokumen acuan. Evidence TOR adalah bukti tentang RO.
Ciri kategori:
""" + "\n".join(f"- {k}: {v}" for k, v in S2_CIRI.items()) + "\n" + BUKAN_CIRI + """
Jawab satu objek JSON berbahasa Indonesia tanpa teks lain dengan kunci ciri, reasoning, kategori.
ciri: untuk K1, K2, dan K3 masing-masing {"ada": true atau false, "bukti": [...], "alasan": "satu kalimat"}. ada=true wajib punya bukti TOR.
""" + BUKTI + """
Bukti hanya dari evidence TOR.
reasoning: jelaskan ciri yang ada dan tidak ada di TOR.
kategori: kategori pertama (K1, lalu K2, lalu K3) yang cirinya ada; bila tidak ada, K4.
Bentuk jawaban: {"ciri":{"K1":{"ada":false,"bukti":[],"alasan":"..."},"K2":{...},"K3":{...}},"reasoning":"...","kategori":"..."}""")
S2_TANPA = "Tidak ada ciri K1, K2, atau K3 yang terbukti di TOR, sehingga RO masuk K4 (non-strategis)."


def plan_s2(doc_id, items, B):
    """Gabungan bagian TOR dan acuan untuk KAT-K1..K4 -> satu rencana S2 (jendela B)."""
    chunks = list({c["text"]: c for k in S2 if k in items for c in items[k]["chunk_tor"]}.values())
    acuan = list({a["text"]: a for k in S2 if k in items for a in items[k].get("acuan") or []}.values())
    q = {"item": "KAT-S2", "chunk_tor": chunks, "acuan": acuan, "fallback": any(items[k]["fallback"] for k in S2 if k in items), "query": ""}
    p = plan(doc_id, q, B)
    return p


def msgs_s2(doc_id, tor_ev, ref_ev, jendela=None):
    system = SYSTEM_S2_SATU + TABLE_RULE + (ACUAN_RULE_S2 if ref_ev else "")
    ev = _blocks(tor_ev + ref_ev) if tor_ev else TANPA_TOR + ("\n\n" + _blocks(ref_ev) if ref_ev else "")
    note = (f"\n\nJENDELA {jendela[0]} dari {jendela[1]}: evidence ini hanya sebagian TOR, bagian lain dinilai terpisah. "
            "Tandai ada=true hanya bila ciri terbukti di jendela ini.") if jendela and jendela[1] > 1 else ""
    user = f"REVIEW {doc_id}\n\nKATEGORISASI RO (K1-K4){note}\n\nEVIDENCE:\n\n{ev}\n\nJawab JSON saja."
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def verify_s2(out, evidence):
    """Jawaban S2 -> kesalahan. ada=true wajib punya bukti TOR yang lolos cek bukti."""
    if not isinstance(out, dict) or not isinstance(out.get("ciri"), dict):
        return ["PARSE_FAILED"]
    by_id, err = {e["evidence_id"]: e for e in evidence}, []
    for k in ("K1", "K2", "K3"):
        c = out["ciri"].get(k)
        if not isinstance(c, dict) or not isinstance(c.get("ada"), bool):
            err.append(f"CIRI_{k}_TIDAK_VALID"); continue
        bukti = c.get("bukti") if isinstance(c.get("bukti"), list) else []
        if c["ada"] and not bukti:
            err.append(f"{k}_TANPA_BUKTI")
        for b in bukti:
            err += [f"{k}_{x}" for x in bukti_errors(f"KAT-{k}", b, by_id)]
    return sorted(set(err))


def gabung_s2(hasil):
    """hasil: [(jawaban, kesalahan)] per jendela -> ({KAT-K1..K4: jawaban v8}, kategori, tanda).
    Ciri dihitung ada bila ada=true dan buktinya lolos cek (OR antar jendela); kategori = K pertama yang ada, selain itu K4."""
    ada, bukti, alasan, tanda, model_kat = {}, {}, {}, [], []
    for a, e in hasil:
        if not isinstance(a, dict) or not isinstance(a.get("ciri"), dict):
            continue
        model_kat.append(a.get("kategori"))
        for k in ("K1", "K2", "K3"):
            c = a["ciri"].get(k) if isinstance(a["ciri"].get(k), dict) else {}
            valid = c.get("ada") is True and c.get("bukti") and not any(x.startswith(k + "_") for x in e)
            if valid:
                ada[k] = True; bukti.setdefault(k, []).extend(c["bukti"]); alasan.setdefault(k, str(c.get("alasan", "")))
            elif c.get("ada") is True:
                tanda.append(f"ciri {k} ditolak saringan bukti")
            alasan.setdefault(k, str(c.get("alasan", "")))
    kat = next((k for k in ("K1", "K2", "K3") if ada.get(k)), "K4")
    if model_kat and kat not in model_kat:
        tanda.append(f"kategori model {model_kat} berbeda dengan keputusan kode {kat}")
    out = {}
    for k in ("K1", "K2", "K3", "K4"):
        st = "MATCH" if k == kat else "NOT_MATCH"
        out[f"KAT-{k}"] = {"bukti": bukti.get(k, []) if st == "MATCH" else [], "reasoning": S2_TANPA if k == "K4" else alasan.get(k, ""),
                           "status": st, "recommendation": "-"}
    return out, kat, sorted(set(tanda))
