"""Kriteria TOR Bagian I yang dinilai LLM Tim A (checklist I.M sampai I.R).

Model Tim A di-fine-tune dengan kalimat kriteria ini apa adanya (dataset ``train``, 3.899 contoh), jadi
isinya tidak boleh diubah ROCAN: butirnya masuk sebagai item bawaan yang hanya bisa diaktifkan atau
dinonaktifkan. Teksnya mengikuti "Lampiran Prompt Model I.M-I.R" Tim A versi 1.1 (29 November 2026).

- Kunci = ``display_code`` di checklist klien. ``tim_a_code`` = kunci JSON yang dipakai model
  (``I.P`` bukan ``I.P.1``).
- ``bagian`` = satu panggilan model: butir yang sebangsa dinilai bersama, butir induk (mis. ``I.M.1``)
  diturunkan dari anaknya.
- ``tor_sections`` = bagian TOR yang dikirim sebagai isi (lihat ``sections.TOR_SECTIONS``).
"""
from __future__ import annotations

from typing import Any

TIM_A_CRITERIA: dict[str, dict[str, Any]] = {
    "I.M.1": {
        "tim_a_code": "I.M.1", "bagian": "I.M", "name": "Latar Belakang", "description": "",
        "rule": "LOGIS hanya bila I.M.2 dan I.M.3 keduanya LOGIS.",
        "tor_sections": ["latar_belakang", "dasar_hukum", "gambaran_umum"],
    },
    "I.M.2": {
        "tim_a_code": "I.M.2", "bagian": "I.M", "name": "Dasar Hukum",
        "description": "ada dasar hukum tugas fungsi unit dan/atau ketentuan yang terkait langsung dengan RO",
        "rule": "LOGIS bila menyebut minimal satu peraturan (UU, PP, Perpres, Permen, Kepmen, dsb.) yang relevan. "
                "TIDAK LOGIS bila tidak ada peraturan, atau semuanya milik kegiatan lain.",
        "tor_sections": ["latar_belakang", "dasar_hukum"],
    },
    "I.M.3": {
        "tim_a_code": "I.M.3", "bagian": "I.M", "name": "Gambaran Umum",
        "description": "ada gambaran RO dan volumenya",
        "rule": "LOGIS bila menjelaskan apa yang dihasilkan RO dan menyebut volumenya (angka + satuan), atau volumenya sama "
                "dengan identitas. TIDAK LOGIS bila hanya latar umum, membahas kegiatan lain, atau tanpa volume.",
        "tor_sections": ["latar_belakang", "gambaran_umum"],
    },
    "I.N.1": {
        "tim_a_code": "I.N.1", "bagian": "I.N", "name": "Penerima Manfaat",
        "description": "ada penerima manfaat internal dan/atau eksternal K/L",
        "rule": "LOGIS bila menyebut siapa penerimanya. TIDAK LOGIS bila hanya menyebut manfaat kegiatan tanpa penerimanya, "
                "atau isinya bukan tentang penerima manfaat.",
        "tor_sections": ["penerima_manfaat"],
    },
    "I.O.1": {
        "tim_a_code": "I.O.1", "bagian": "I.O", "name": "Strategi Pencapaian Keluaran", "description": "",
        "rule": "LOGIS hanya bila I.O.2 dan I.O.3 keduanya LOGIS.",
        "tor_sections": ["strategi_pencapaian_keluaran", "metode_pelaksanaan", "tahapan_waktu_pelaksanaan"],
    },
    "I.O.2": {
        "tim_a_code": "I.O.2", "bagian": "I.O", "name": "Metode Pelaksanaan",
        "description": "ada cara pelaksanaan berupa kontraktual atau swakelola. Kontraktual = dikerjakan penyedia/pihak ketiga "
                       "melalui pengadaan (termasuk jasa konsultan atau EO). Swakelola = dikerjakan sendiri oleh unit/tim "
                       "internal atau bersama instansi lain",
        "rule": "LOGIS bila menyebut salah satu atau keduanya. TIDAK LOGIS bila tidak menyebut keduanya, walaupun langkah "
                "kerja dijelaskan.",
        "tor_sections": ["strategi_pencapaian_keluaran", "metode_pelaksanaan"],
    },
    "I.O.3": {
        "tim_a_code": "I.O.3", "bagian": "I.O", "name": "Tahapan dan Waktu Pelaksanaan",
        "description": "ada tahapan dan waktu pelaksanaan untuk mencapai RO",
        "rule": "LOGIS bila ada urutan tahapan DAN keterangan waktu (bulan, triwulan, periode, jadwal) yang mengarah ke RO. "
                "TIDAK LOGIS bila tahapan tanpa waktu, waktu tanpa tahapan, atau tahapannya untuk kegiatan lain.",
        "tor_sections": ["strategi_pencapaian_keluaran", "tahapan_waktu_pelaksanaan"],
    },
    "I.P.1": {
        "tim_a_code": "I.P", "bagian": "I.P", "name": "Kurun Waktu Pencapaian Keluaran",
        "description": "ada kurun waktu untuk mencapai keluaran",
        "rule": "LOGIS bila menyebut rentang atau lama waktu (mis. 'Januari-Desember 2026', '12 bulan', 'Tahun Anggaran 2026'). "
                "TIDAK LOGIS bila tidak ada keterangan waktu atau isinya bukan tentang waktu.",
        "tor_sections": ["kurun_waktu"],
    },
    "I.Q.1": {
        "tim_a_code": "I.Q", "bagian": "I.Q", "name": "Biaya yang Diperlukan", "description": "",
        "rule": "LOGIS bila semua syarat terpenuhi: (1) bagian Biaya menyebut nilai TOTAL biaya/anggaran dalam rupiah "
                "(rincian per komponen tanpa nilai total belum memenuhi); (2) Total Biaya RAB tersedia pada Data Pembanding RAB; "
                "(3) nilai total biaya di TOR sama dengan Total Biaya RAB. TIDAK LOGIS bila salah satu syarat tidak terpenuhi, "
                "termasuk bila Total Biaya RAB \"tidak tersedia\". Pernyataan 'RAB terlampir' atau rujukan lain ke RAB tidak wajib "
                "dan tidak memengaruhi penilaian.",
        # Baris kriteria tambahan sesudah butir ini (spesifikasi prompt Tim A v1.1).
        "notes": ["Data Pembanding RAB berasal dari ekstraksi RAB, bukan isi TOR: jangan dikutip sebagai bukti isi TOR; "
                  "boleh disebut nilainya."],
        "tor_sections": ["biaya"],
    },
    "I.R.1": {
        "tim_a_code": "I.R", "bagian": "I.R", "name": "Manajemen Risiko",
        "description": "ada informasi manajemen risiko",
        "rule": "LOGIS bila menyebut minimal satu risiko, yaitu kejadian atau kondisi yang dapat menghambat pencapaian RO; "
                "mitigasi tidak wajib. TIDAK LOGIS bila tidak menyebut risiko apa pun, atau isinya bukan manajemen risiko "
                "(salah tempat atau hanya templat/judul kolom).",
        "tor_sections": ["manajemen_risiko"],
    },
}


def checklist_text(code: str) -> tuple[str, str]:
    """``(criterion, pass_criteria)`` untuk tampilan checklist, dari teks yang dilatihkan ke model."""
    entry = TIM_A_CRITERIA[code]
    criterion = f"{entry['name']}: {entry['description']}" if entry["description"] else entry["name"]
    return criterion, entry["rule"]
