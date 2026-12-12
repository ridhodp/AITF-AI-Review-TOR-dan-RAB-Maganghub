from dataclasses import dataclass, field

from app.core.config import settings


@dataclass
class Config:
    tor_file: str = "TOR"

    tor_chunk: tuple = (900, 100)
    # Sama dengan recode. Token llama-index berbeda dari token Qwen; potongan yang melebihi EMBEDDING_MAX_SEQ_LENGTH
    # (1024) terpotong saat di-embed.
    query_chunks: list = field(default_factory=lambda: [(900, 100)])

    acuan_collection: str = field(default_factory=lambda: settings.QDRANT_COLLECTION_NAME)
    acuan_category_field: str = "category"
    acuan_vector_name: str | None = None
    # Pencarian dense exact (brute force), juga saat memakai filter. False = HNSW: lebih cepat, tetapi terbukti
    # melewatkan tetangga terdekat di koleksi acuan.
    acuan_exact: bool = True
    acuan_fields: dict = field(default_factory=lambda: {
        "text": "chunk_text", "file": "title", "section_title": "headings",
        "page_start": "page_numbers", "page_end": "page_numbers", "id": None,
        "pasal": "pasal"})

    search_mode: str = "dense"
    fusion: str = "weighted"
    w_dense: float = 0.75
    w_bm25: float = 0.25
    dense_candidates: int = 50
    bm25_candidates: int = 50
    bm25_stopwords: bool = True  # buang stopword Bahasa Indonesia saat tokenisasi BM25 (indeks dan query)
    retrieve_chunks: int = 10
    top_sections: int = 1
    pool_k: int = 20  # kandidat acuan per chunk TOR
    pool_k_maks: int = 200  # top_k belum penuh setelah max_per_dokumen -> pool dilebarkan (x2) sampai batas ini
    top_k: int = 5

    final_k: int = 5
    min_score: float = 0.0  # buang kandidat acuan dengan skor dense di bawah ini (0 = nonaktif)
    dedupe_bagian: bool = False  # satu kandidat per (dokumen, bagian)
    # Maks kandidat dari dokumen acuan yang sama di top_k/final_k (0 = tanpa batas). Slot yang dibuang diisi dari pool,
    # jadi jumlahnya tetap top_k kecuali kandidat habis (mis. karena min_score).
    max_per_dokumen: int = 0
    batas_per: str = "dokumen"  # kunci max_per_dokumen: "dokumen" (judul) | "kategori" (Renstra induk + Lampiran = 1)


# Checklist Screening 1 (butir II.A.1, II.B.1, II.B.2).
#
# acuan: list = filter kategori dokumen acuan; True = seluruh collection; False = tanpa acuan (hanya chunking TOR).
CHECKLISTS_SCREENING1 = {
    "II.A.1": {
        # hanya kategori yang disebut checklist; PMK/SBM/Perpres lain terbukti menarik acuan tak relevan
        "acuan": ["pkpn", "pn", "renstra", "direktif_presiden"],
        "teks": "Terdapat keterkaitan dengan PKPN/PN/Renstra/Direktif Presiden/Direktif Menteri?",
        "queries": {
            # Gambaran Umum didahulukan: syarat lolos menilai Gambaran Umum.
            "klasifikasi": "gambaran umum, latar belakang, pendahuluan, pembukaan, rincian output, dasar hukum",
        },
        "urut_kata_kunci": True,  # section dipilih menurut urutan kata kunci di atas, bukan urutan kemunculan di TOR
        # Jalur rujukan: PN/Asta Cita/Perpres/Inpres/Kepmen yang disebut TOR -> pencocokan persis; PKPN/klaster/program
        # prioritas tanpa nomor -> kalimatnya saja, hybrid. Lihat rujukan_acuan.py.
        "rujukan": {"kategori": ["pn", "pkpn", "renstra", "direktif_presiden"], "top_kalimat": 3},
    },
    "II.B.1": {
        "acuan": False,
        "teks": "Terdapat penjelasan mengenai Rincian Output dalam aspek 5W + 1H (what, why, who, when, where, how)",
        "queries": {
            # Sampul memuat nama RO, volume, dan satuan (syarat lolos WHAT data latih EXP05; contoh data latih mengutip Sampul).
            "WHAT": "kerangka acuan kerja, term of reference, rincian output, latar belakang, gambaran umum",
            "WHY": "latar belakang, gambaran umum",
            "WHO": "penerima manfaat",
            "WHEN": "timeline, workplan, strategi pencapaian keluaran, tahapan dan waktu pelaksanaan, kurun waktu pencapaian keluaran",
            "WHERE": "tempat pelaksanaan, strategi pencapaian keluaran, metode pelaksanaan, lokasi pelaksanaan",
            "HOW": "strategi pencapaian keluaran, metode pelaksanaan, tahapan dan waktu pelaksanaan",
        },
    },
    "II.B.2": {
        "acuan": False,
        "teks": "Terdapat penjelasan mengenai Manajemen Risiko program yang berupa identifikasi kejadian, kondisi, atau faktor yang berpotensi memengaruhi pencapaian Rincian Output, beserta strategi mitigasinya",
        "queries": {
            "RISIKO": "manajemen risiko, identifikasi risiko dan strategi mitigasi",
        },
    },
}


# Checklist Screening 2: klasifikasi kategori RO (K1-K4). Field: kategori, acuan, teks, queries.
# Aplikasi TIDAK memakai dict ini: checklist Screening 2 dibuat dari data halaman Kategori
# (app.services.review.references.screening2_checklists). Disimpan sama dengan recode untuk eksperimen dan skrip.
# queries: kata kunci JUDUL section TOR yang dibaca. 'rincian output' = cover TOR (Program, Kegiatan, Rincian Output).
# K4 = kategori terakhir (acuan False, tanpa query): RO yang tidak match kategori lain jatuh ke sini.
CHECKLISTS_SCREENING2 = {
    "K1": {
        "kategori": 1,
        "teks": "Apakah RO merupakan RO wajib dan mengikat seperti Prioritas Presiden, belanja operasional dasar, layanan inti PNBP, layanan publik esensial, Operational Maintenance (OM)?",
        "acuan": ["pkpn"],
        "queries": {
            "RINCIAN_OUTPUT": "rincian output",   # cover: RO, sasaran, indikator
            "DASAR_HUKUM": "dasar hukum, landasan hukum, dasar pelaksanaan",
            "LATAR_BELAKANG": "latar belakang, gambaran umum, pendahuluan",
        },
    },
    "K2": {
        "kategori": 2,
        "teks": "Apakah RO merupakan Prioritas Menteri, pengembangan layanan publik esensial, pendukung PNBP, kontrak multiyears/tahun jamak, amanat Inpres, amanat Perpres?",
        "acuan": ["direktif_presiden", "perpres"],
        "queries": {
            "RINCIAN_OUTPUT": "rincian output",
            "DASAR_HUKUM": "dasar hukum, landasan hukum, dasar pelaksanaan",
            "LATAR_BELAKANG": "latar belakang, gambaran umum, pendahuluan",
            "KURUN_WAKTU": "kurun waktu pencapaian keluaran",
        },
    },
    "K3": {
        "kategori": 3,
        "teks": "Apakah RO merupakan pendukung Prioritas Presiden secara tidak langsung, atau terkait Renstra namun tidak memenuhi Kriteria Kategori 1 maupun Kategori 2, atau layanan dukungan manajemen?",
        "acuan": ["renstra"],
        "queries": {
            "RINCIAN_OUTPUT": "rincian output",   # cover: Program, Sasaran, Indikator Kinerja Kegiatan
            "LATAR_BELAKANG": "latar belakang, gambaran umum, pendahuluan",
        },
    },
    "K4": {
        "kategori": 4,
        "acuan": False,
        "teks": "Apakah RO tidak terkait dengan Prioritas Nasional, tugas dan fungsi Satker, maupun kinerja strategis kementerian?",
        "queries": {},
    },
}


# Profil siap pakai: Screener(**SCREENING1) / Screener(**SCREENING2). Urutan kategori Screening 2 = urutan entri di
# CHECKLISTS_SCREENING2 (K4 paling akhir). Jalur narasi memakai dense, top-5 (S1 maks 3 per judul dokumen);
# hybrid hanya dipakai jalur rujukan tanpa nomor (rujukan_acuan.py).
# S1: ablasi 11 TOR, dense + maks 3 per dokumen terbaik (P@5 0.80 / R@5 0.71).
SCREENING1 = dict(cfg=Config(search_mode="dense", max_per_dokumen=3, batas_per="dokumen", top_k=5, final_k=5),
                  checklists=CHECKLISTS_SCREENING1, finder="judul", with_info=False)
# S2: dense (ablasi 12 TOR: dense ~ hybrid). Tanpa batas per dokumen sampai diablasi: kategori pkpn praktis hanya
# 2 dokumen, sehingga batas 3 melebarkan pool sampai peringkat ~150 dan menarik chunk di bawah min_score.
SCREENING2 = dict(cfg=Config(search_mode="dense", min_score=0.45, dedupe_bagian=True, max_per_dokumen=0, top_k=5, final_k=5),
                  checklists=CHECKLISTS_SCREENING2, finder="judul", with_info=True)
