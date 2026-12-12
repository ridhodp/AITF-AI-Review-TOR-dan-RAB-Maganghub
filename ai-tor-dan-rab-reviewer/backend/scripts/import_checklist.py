"""Masukkan checklist klien ("Checklist Reviu Analisis.xlsx") ke checklist yang berlaku.

Isinya tertulis langsung di skrip ini (disalin dari workbook; izin menyimpannya di repository
private sudah ada), jadi tidak perlu berkas apa pun. Untuk mengubah isi checklist, sunting
daftar di bawah lalu jalankan lagi.

- ``AI_ITEMS``: item buatan ROCAN yang diperiksa LLM Tim B (Bagian II dan IV.A), urut seperti workbook.
  Hanya baris yang terlihat: baris tersembunyi di workbook (mis. II.B.1-II.B.4 "kerangka logis" versi lama)
  sudah tidak dipakai klien.
- ``BUILTIN_ITEMS``: pemeriksaan bawaan milik Tim A, tidak bisa diubah ROCAN: Bagian I dan III (rule-based,
  kecuali I.M-I.R yang dinilai LLM Tim A), IV.B BAS dan IV.C SBM lewat tabel acuan, IV.D biaya pendukung
  ≤30% lewat aturan. Masuk ke tabel ``checklist_builtin_items`` lalu ke checklist.
- ``CATEGORY_TRAITS``, ``CATEGORY_EXAMPLES``, dan ``CATEGORY_DESCRIPTIONS``: isi halaman Kategori K1–K4. Nama
  kategori tidak diubah.

Item AI dimasukkan lewat aturan yang sama dengan halaman Checklist (salin saat diubah bila
checklist sudah dipakai review, aktif otomatis saat lengkap).

Aman dijalankan berulang: item yang kode dan pertanyaannya sudah ada dilewati, dan isian kategori yang
sudah terisi (deskripsi, ciri, atau contoh) tidak diubah; yang masih kosong diisi.

``--replace``: isi skrip ini menjadi isi utuh checklist. Item lain (mis. data uji) dinonaktifkan,
bukan dihapus, dan deskripsi, ciri, serta contoh kategori diganti. Item ditambahkan lebih dulu, baru
yang lain dinonaktifkan, agar checklist aktif tidak sempat kosong.

``--categories-only``: hanya mengganti deskripsi, ciri, dan contoh kategori dengan isi skrip ini (mis. setelah teks ciri
untuk prompt kategorisasi Tim B diperbarui). Checklist tidak disentuh, jadi aman di server yang sudah berjalan.

``--reset --konfirmasi``: **hapus semua pengajuan** (beserta run, hasil review, dan file PDF-nya),
semua versi checklist, dan semua pemeriksaan bawaan, lalu isi ulang checklist dari skrip ini.
Termasuk pengajuan yang tertahan "Menunggu reviu" karena dulu belum ada checklist.
Hanya untuk server berisi data uji. Lihat dulu daftarnya dengan ``--reset --dry-run``.

Kode item unik di satu checklist. Bila checklist yang berlaku memakai kode skrip ini untuk item lain
(mis. diisi dengan versi lama skrip, saat bagian I dan III masih item buatan ROCAN), skrip berhenti
tanpa mengubah apa pun dan menyarankan ``--reset``.

``--username`` boleh dilewati bila hanya ada satu akun ROCAN aktif.

Contoh (di folder aplikasi):
    docker compose exec api python scripts/import_checklist.py --username miel90 --dry-run
    docker compose exec api python scripts/import_checklist.py --username miel90
    docker compose exec api python scripts/import_checklist.py --username miel90 --replace
    docker compose exec api python scripts/import_checklist.py --categories-only
    docker compose exec api python scripts/import_checklist.py --reset --dry-run
    docker compose exec api python scripts/import_checklist.py --reset --konfirmasi
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import ValidationError  # noqa: E402
from sqlalchemy import delete, func  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.models.checklist_builtin_item import ChecklistBuiltinItem  # noqa: E402
from app.models.checklist_version import ChecklistVersion  # noqa: E402
from app.models.hasil_review import HasilReview  # noqa: E402
from app.models.review_request import ReviewRequest  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402
from app.schemas.category import CategoryUpdate  # noqa: E402
from app.schemas.checklist import ChecklistItemWrite  # noqa: E402
from app.services import category_service  # noqa: E402
from app.services import checklist_service as service  # noqa: E402
from app.services.checklist_builtin_service import BuiltinItemInput, Summary, import_items  # noqa: E402
from app.services.review import llm_config  # noqa: E402
from app.services.file_storage import get_file_storage_service  # noqa: E402
from app.services.review.sections import ALL_TOR  # noqa: E402
from app.services.review.tim_a_criteria import TIM_A_CRITERIA, checklist_text  # noqa: E402

# ---------------------------------------------------------------------------
# Isi checklist (disalin dari "Checklist Reviu Analisis.xlsx")
# ---------------------------------------------------------------------------

_WORKBOOK_ITEMS = [{'display_code': 'I.A.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi Kementerian/Lembaga?',
  'pass_criteria': 'Terdapat informasi Kementerian/Lembaga dalam hal ini harus tertulis Kementerian '
                   'Komunikasi dan Digital',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.B.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi Unit Eselon I/II?',
  'pass_criteria': 'Terdapat informasi Unit Eselon I/II sebagai penanggung jawab Kegiatan yang berada di '
                   'bawah Kementerian Komunikasi dan Digital',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.C.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi Program?',
  'pass_criteria': 'Terdapat informasi Program yang merupakan penjabaran kebijakan Kementerian/Lembaga di '
                   'bidang tertentu yang dilaksanakan dalam bentuk upaya yang berisi satu atau beberapa '
                   'Kegiatan dengan menggunakan sumber daya yang disediakan untuk mencapai hasil yang '
                   'terukur sesuai dengan misinya',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.D.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi Sasaran Program?',
  'pass_criteria': 'Terdapat informasi Sasaran Program yang mencerminkan hasil kinerja Program yang ingin '
                   'dicapai secara nasional. Sasaran Program umumnya menggunakan pilihan kata seperti '
                   '“terwujudnya”, “terjaganya”, “meningkatnya”, “terciptanya”, dan sebagainya',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.E.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi Indikator Kinerja Program?',
  'pass_criteria': 'Terdapat informasi Indikator Kinerja Program yang merupakan alat ukur untuk menilai '
                   'capaian kinerja Program. Indikator Kinerja Program disusun dengan nomenklatur yang '
                   'mencerminkan capaian Sasaran Program dan rumusannya dapat bersifat '
                   'kualitatif/kuantitatif. Indikator Kinerja Program umumnya menggunakan pilihan kata awal '
                   'seperti “jumlah”, “persentase”, “nilai”, “angka”, “prevalensi”, “luas” , “volume”, dan '
                   'sebagainya',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.F.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi Kegiatan?',
  'pass_criteria': 'Terdapat informasi Kegiatan yang merupakan nomenklatur yang menggambarkan aktivitas yang '
                   'dilakukan oleh Unit Eselon II yang bersangkutan untuk menunjang Program yang telah '
                   'ditentukan. Kegiatan merupakan bagian dari Program yang terdiri atas sekumpulan tindakan '
                   'pengerahan sumber daya baik yang berupa personil (sumber daya manusia), barang modal '
                   'termasuk peralatan dan teknologi, dana, dan/atau kombinasi dari beberapa atau semua '
                   'jenis sumber daya tersebut sebagai Masukan (input) untuk menghasilkan Keluaran (output) '
                   'dalam bentuk barang/jasa',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.G.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi Sasaran Kegiatan?',
  'pass_criteria': 'Terdapat informasi Sasaran Kegiatan yang mencerminkan capaian yang terkait dengan '
                   'sasaran Rencana Kerja Pemerintah (RKP) serta tugas dan fungsi Kementerian Komunikasi dan '
                   'Digital. Sasaran Kegiatan disusun dengan nomenklatur yang mencerminkan capaian Sasaran '
                   'Program dari Unit Eselon I. Sasaran Kegiatan umumnya menggunakan pilihan kata seperti '
                   '“terwujudnya”, “terjaganya”, “meningkatnya”, “terciptanya”, dan sebagainya',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.H.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi Indikator Kinerja Kegiatan?',
  'pass_criteria': 'Terdapat informasi Indikator Kinerja Kegiatan yang merupakan alat ukur untuk menilai '
                   'capaian Kinerja Kegiatan dan rumusannya dapat bersifat kualitatif/kuantitatif. '
                   'Nomenklatur Indikator Kinerja Kegiatan harus mencerminkan capaian Sasaran Kegiatan',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.I.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi Klasifikasi Rincian Output?',
  'pass_criteria': 'Terdapat informasi Klasifikasi Rincian Output yang merupakan kumpulan atas Rincian '
                   'Output yang disusun dengan mengelompokkan atau mengklasifikasikan muatan Keluaran '
                   '(output) Kegiatan yang sejenis/serumpun berdasarkan sektor/bidang/jenis tertentu secara '
                   'sistematis',
  'source': 'PMK 41/2026 dan list pada SEB No. 6/2025 dan 3/MK/AG/2025'},
 {'display_code': 'I.J.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi Rincian Output?',
  'pass_criteria': 'Terdapat informasi Rincian Output berupa barang atau jasa riil yang merupakan hasil '
                   'akhir dari pelaksanaan Kegiatan dalam mendukung pencapaian sasaran pembangunan nasional '
                   'yang dihasilkan oleh Unit Eselon II Kementerian/Lembaga yang berfokus pada isu tertentu '
                   'serta berkaitan langsung dengan tugas dan fungsi Unit Eselon II tersebut dalam mendukung '
                   'pencapaian Sasaran Kegiatan yang telah ditetapkan',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.K.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi Volume Rincian Output?',
  'pass_criteria': 'Terdapat informasi Volume Rincian Output yang merupakan jumlah/banyaknya kuantitas '
                   'Rincian Output',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.L.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi Satuan Rincian Output?',
  'pass_criteria': 'Terdapat informasi Satuan Rincian Output yang merupakan satuan ukur yang digunakan dalam '
                   'rangka pengukuran kuantitas Rincian Output sesuai dengan karakteristiknya',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.M.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi Latar Belakang?',
  'pass_criteria': 'Terdapat informasi Latar Belakang yang di dalamnya terdapat informasi Dasar Hukum dan '
                   'Gambaran Umum',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.M.2',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam Latar Belakang terdapat informasi Dasar Hukum?',
  'pass_criteria': 'Terdapat informasi Dasar Hukum tugas fungsi dan/atau ketentuan yang terkait langsung '
                   'dengan Rincian Output yang akan dilaksanakan',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.M.3',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam Latar Belakang terdapat informasi Gambaran Umum?',
  'pass_criteria': 'Terdapat informasi Gambaran Umum mengenai Rincian Output dan Volumenya',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.N.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi Penerima Manfaat?',
  'pass_criteria': 'Terdapat informasi Penerima Manfaat baik internal dan/atau eksternal K/L',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.O.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi Strategi Pencapaian Keluaran?',
  'pass_criteria': 'Terdapat informasi Strategi Pencapaian Keluaran yang di dalamnya terdapat informasi '
                   'Metode Pelaksanaan, Tahapan dan Waktu Pelaksanaan',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.O.2',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam Strategi Pencapaian Keluaran terdapat informasi Metode Pelaksanaan?',
  'pass_criteria': 'Terdapat informasi Metode Pelaksanaan yang memuat cara pelaksanaannya berupa kontraktual '
                   'atau swakelola',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.O.3',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam Strategi Pencapaian Keluaran terdapat informasi Tahapan dan Waktu '
               'Pelaksanaan?',
  'pass_criteria': 'Terdapat informasi Tahapan dan Waktu Pelaksanaan yang digunakan dalam pencapaian Rincian '
                   'Output',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.P.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi Kurun Waktu Pencapaian Keluaran?',
  'pass_criteria': 'Terdapat informasi Kurun Waktu Pencapaian Keluaran yang memuat Kurun Waktu dalam '
                   'Pencapaian Keluaran',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.Q.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi Biaya yang Diperlukan?',
  'pass_criteria': 'Terdapat informasi Biaya yang Diperlukan untuk pencapaian Keluaran dan terdapat '
                   'penjelasan bahwa rincian biaya sesuai dengan RAB terlampir',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.R.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi Manajemen Risiko?',
  'pass_criteria': 'Terdapat informasi Manajemen Risiko',
  'source': 'Kepmen'},
 {'display_code': 'I.S.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi Penanggung Jawab yang disertai dengan Tanda Tangan?',
  'pass_criteria': 'Terdapat informasi nama penanggung jawab Kegiatan yang disertai Tanda Tangan',
  'source': 'PMK 41/2026'},
 {'display_code': 'I.T.1',
  'section': 'I. Format dan kelengkapan TOR',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'tor',
  'criterion': 'Apakah di dalam TOR terdapat informasi NIP?',
  'pass_criteria': 'Terdapat informasi Nomor Induk Pegawai (NIP) penanggung jawab Kegiatan',
  'source': 'PMK 41/2026'},
 {'display_code': 'II.A.1',
  'section': 'II. Kualitas program',
  'inspection_type': 'substance',
  'method': 'llm_rag',
  'applies_to': 'tor',
  'criterion': 'Apakah selaras dengan PKPN/PN/Renstra/Direktif Presiden/Direktif Menteri?',
  'pass_criteria': 'Terdapat keterkaitan dengan PKPN/PN/Renstra/Direktif Presiden/Direktif Menteri?',
  'source': 'Draf Kepmen'},
 {'display_code': 'II.B.1',
  'section': 'II. Kualitas program',
  'inspection_type': 'substance',
  'method': 'llm_rag',
  'applies_to': 'tor',
  'criterion': 'Apakah telah sesuai standar kualitas dokumen perencanaan?',
  'pass_criteria': 'Terdapat penjelesan mengenai Rincian Output dalam aspek 5W + 1H (what, why, who, when, '
                   'where, how)',
  'source': 'Draf Kepmen'},
 {'display_code': 'II.B.2',
  'section': 'II. Kualitas program',
  'inspection_type': 'substance',
  'method': 'llm_rag',
  'applies_to': 'tor',
  'criterion': 'Apakah telah sesuai standar kualitas dokumen perencanaan?',
  'pass_criteria': 'Terdapat penjelasan mengenai manajemen risiko program yang berupa identifikasi kejadian, '
                   'kondisi, atau faktor yang berpotensi memengaruhi pencapaian Rincian Output, beserta '
                   'strategi mitigasinya',
  'source': 'Draf Kepmen'},
 {'display_code': 'III.A.1',
  'section': 'III. Format dan kelengkapan RAB',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'rab',
  'criterion': 'Apakah di dalam RAB terdapat informasi Kementerian/Lembaga?',
  'pass_criteria': 'Terdapat informasi Kementerian/Lembaga dalam hal ini harus tertulis Kementerian '
                   'Komunikasi dan Digital',
  'source': 'PMK 41/2026'},
 {'display_code': 'III.B.1',
  'section': 'III. Format dan kelengkapan RAB',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'rab',
  'criterion': 'Apakah di dalam RAB terdapat informasi Unit Eselon II/Satuan Kerja?',
  'pass_criteria': 'Terdapat informasi Unit Eselon II/Satuan Kerja sebagai penanggung jawab Kegiatan yang '
                   'berada di bawah Kementerian Komunikasi dan Digital',
  'source': 'PMK 41/2026'},
 {'display_code': 'III.C.1',
  'section': 'III. Format dan kelengkapan RAB',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'rab',
  'criterion': 'Apakah di dalam RAB terdapat informasi Kegiatan?',
  'pass_criteria': 'Terdapat informasi Kegiatan yang merupakan nomenklatur yang menggambarkan aktivitas yang '
                   'dilakukan oleh Unit Eselon II yang bersangkutan untuk menunjang Program yang telah '
                   'ditentukan. Kegiatan merupakan bagian dari Program yang terdiri atas sekumpulan tindakan '
                   'pengerahan sumber daya baik yang berupa personil (sumber daya manusia), barang modal '
                   'termasuk peralatan dan teknologi, dana, dan/atau kombinasi dari beberapa atau semua '
                   'jenis sumber daya tersebut sebagai Masukan (input) untuk menghasilkan Keluaran (output) '
                   'dalam bentuk barang/jasa',
  'source': 'PMK 41/2026'},
 {'display_code': 'III.D.1',
  'section': 'III. Format dan kelengkapan RAB',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'rab',
  'criterion': 'Apakah di dalam RAB terdapat informasi Sasaran Kegiatan?',
  'pass_criteria': 'Terdapat informasi Sasaran Kegiatan yang mencerminkan capaian yang terkait dengan '
                   'sasaran Rencana Kerja Pemerintah (RKP) serta tugas dan fungsi Kementerian Komunikasi dan '
                   'Digital. Sasaran Kegiatan disusun dengan nomenklatur yang mencerminkan capaian Sasaran '
                   'Program dari Unit Eselon I. Sasaran Kegiatan umumnya menggunakan pilihan kata seperti '
                   '“terwujudnya”, “terjaganya”, “meningkatnya”, “terciptanya”, dan sebagainya',
  'source': 'PMK 41/2026'},
 {'display_code': 'III.E.1',
  'section': 'III. Format dan kelengkapan RAB',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'rab',
  'criterion': 'Apakah di dalam RAB terdapat informasi Indikator Kinerja Kegiatan?',
  'pass_criteria': 'Terdapat informasi Indikator Kinerja Kegiatan yang merupakan alat ukur untuk menilai '
                   'capaian Kinerja Kegiatan dan rumusannya dapat bersifat kualitatif/kuantitatif. '
                   'Nomenklatur Indikator Kinerja Kegiatan harus mencerminkan capaian Sasaran Kegiatan',
  'source': 'PMK 41/2026'},
 {'display_code': 'III.F.1',
  'section': 'III. Format dan kelengkapan RAB',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'rab',
  'criterion': 'Apakah di dalam RAB terdapat informasi Klasifikasi Rincian Output?',
  'pass_criteria': 'Terdapat informasi Klasifikasi Rincian Output yang merupakan kumpulan atas Rincian '
                   'Output yang disusun dengan mengelompokkan atau mengklasifikasikan muatan Keluaran '
                   '(output) Kegiatan yang sejenis/serumpun berdasarkan sektor/bidang/jenis tertentu secara '
                   'sistematis',
  'source': 'PMK 41/2026 dan list pada SEB No. 6/2025 dan 3/MK/AG/2025'},
 {'display_code': 'III.G.1',
  'section': 'III. Format dan kelengkapan RAB',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'rab',
  'criterion': 'Apakah di dalam RAB terdapat informasi Rincian Output?',
  'pass_criteria': 'Terdapat informasi Rincian Output berupa barang atau jasa riil yang merupakan hasil '
                   'akhir dari pelaksanaan Kegiatan dalam mendukung pencapaian sasaran pembangunan nasional '
                   'yang dihasilkan oleh Unit Eselon II Kementerian/Lembaga yang berfokus pada isu tertentu '
                   'serta berkaitan langsung dengan tugas dan fungsi Unit Eselon II tersebut dalam mendukung '
                   'pencapaian Sasaran Kegiatan yang telah ditetapkan',
  'source': 'PMK 41/2026'},
 {'display_code': 'III.H.1',
  'section': 'III. Format dan kelengkapan RAB',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'rab',
  'criterion': 'Apakah di dalam RAB terdapat informasi Volume?',
  'pass_criteria': 'Terdapat informasi jumlah/banyaknya kuantitas Rincian Output yang dihasilkan',
  'source': 'PMK 41/2026'},
 {'display_code': 'III.I.1',
  'section': 'III. Format dan kelengkapan RAB',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'rab',
  'criterion': 'Apakah di dalam RAB terdapat informasi Satuan Ukur?',
  'pass_criteria': 'Terdapat informasi mengenai satuan ukur yang digunakan dalam rangka pengukuran kuantitas '
                   'Rincian Output sesuai dengan karakteristiknya',
  'source': 'PMK 41/2026'},
 {'display_code': 'III.J.1',
  'section': 'III. Format dan kelengkapan RAB',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'rab',
  'criterion': 'Apakah di dalam RAB terdapat informasi Alokasi Dana?',
  'pass_criteria': 'Terdapat informasi total anggaran yang dibutuhkan untuk pencapaian Klasifikasi Rincian '
                   'Output',
  'source': 'PMK 41/2026'},
 {'display_code': 'III.K.1',
  'section': 'III. Format dan kelengkapan RAB',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'rab',
  'criterion': 'Apakah di dalam RAB terdapat informasi Penanggung Jawab yang disertai dengan Tanda Tangan?',
  'pass_criteria': 'Terdapat informasi nama penanggung jawab Kegiatan yang disertai Tanda Tangan',
  'source': 'PMK 41/2026'},
 {'display_code': 'III.L.1',
  'section': 'III. Format dan kelengkapan RAB',
  'inspection_type': 'format_completeness',
  'method': 'llm',
  'applies_to': 'rab',
  'criterion': 'Apakah di dalam RAB terdapat informasi NIP?',
  'pass_criteria': 'Terdapat informasi Nomor Induk Pegawai (NIP) penanggung jawab Kegiatan',
  'source': 'PMK 41/2026'},
 {'display_code': 'IV.A.1',
  'section': 'IV. Kesesuaian RAB dengan TOR dan standar',
  'inspection_type': 'tor_rab_alignment',
  'method': 'llm',
  'applies_to': 'tor_rab',
  'criterion': 'Apakah RAB sudah menjelaskan kebutuhan anggaran dari TOR?',
  'pass_criteria': 'Terdapat keterkaitan yang jelas dengan kegiatan, output, atau kebutuhan yang tercantum '
                   'dalam TOR dengan setiap komponen biaya dalam RAB.\n'
                   'Contoh keterkaitan yang jelas:\n'
                   '-> Disebutkan dalam TOR akan dilaksanakan ke 10 kota, di RAB juga dirincikan biaya '
                   'perjalanan dinas dan fasilitasi di 10 kota\n'
                   '-> Dijelaskan dalam TOR bahwa diperlukan expertise dari 2 perusahaan ternama sebagai '
                   'narasumber, di RAB juga dirincikan biaya honorarium untuk personil di setiap perusahaan '
                   'tersebut.',
  'source': None}]

_REFERENCE_BUILTIN_ITEMS = [{'display_code': 'IV.B.1',
  'section': 'IV. Kesesuaian RAB dengan TOR dan standar',
  'inspection_type': 'reference_table',
  'method': 'lookup',
  'applies_to': 'rab',
  'criterion': 'Apakah penulisan kodefikasi dan klasifikasi belanja sudah memenuhi ketentuan Bagan Akun '
               'Standar (BAS)?',
  'pass_criteria': 'Terdapat kesesuaian kodefikasi komponen belanja yang seluruhnya telah sesuai dengan '
                   'Bagan Akun Standar (BAS)',
  'source': 'Kedirjen Perbendaharaan\nNo: KEP- 331 /PB/2021'},
 {'display_code': 'IV.C.1',
  'section': 'IV. Kesesuaian RAB dengan TOR dan standar',
  'inspection_type': 'reference_table',
  'method': 'lookup',
  'applies_to': 'rab',
  'criterion': 'Apakah harga satuan tidak melebihi ketentuan di Standar Biaya Masukan (SBM) pada tahun '
               'berjalan?',
  'pass_criteria': 'Informasi harga satuan biaya yang dicantumkan tidak melebihi Standar Biaya Masukan (SBM) '
                   'berdasarkan Regulasi Tahun Anggaran (2026 masih menggunakan PMK, per 2027 menggunakan '
                   'Kepmen Keu)',
  'source': '2026: PMK 32/2025\n2027: PMK 54/2026 dan Kepmenkeu 296/2026'},
 {'display_code': 'IV.D.1',
  'section': 'IV. Kesesuaian RAB dengan TOR dan standar',
  'inspection_type': 'reference_table',
  'method': 'rule',
  'applies_to': 'rab',
  'criterion': 'Apakah komponen biaya pendukug telah mematuhi batas maksimal 30% dari total seluruh biaya '
               'pada RAB?',
  'pass_criteria': 'Biaya komponen pendukung sesuai list dibawah ini secara total proporsi kurang dari atau '
                   'sama dengan 30%\n'
                   'Yang termasuk komponen pendukung:\n'
                   'a) honorarium kegiatan;\n'
                   'b) biaya konsumsi rapat dalam kantor;\n'
                   'c) biaya kegiatan seremonial;\n'
                   'd) biaya percetakan;\n'
                   'e) pengadaan souvenir; dan\n'
                   'f) pengadaan ATK untuk kegiatan.\n'
                   'g) komponen yang substansinya tidak berpengaruh secara langsung terhadap Keluaran.',
  'source': 'Draf Kepmen'}]


# Pembagian pelaksana (diputuskan 23 Nov 2026):
# - Tim A rule-based (Lapis A, lookup, aturan): Bagian I kecuali I.M-I.R, Bagian III, IV.B, IV.C, IV.D.
# - Tim A LLM: I.M-I.R, teks kriterianya terkunci (lihat ``tim_a_criteria``); bawaan, hanya bisa diaktifkan.
# - Tim B LLM / LLM + RAG: item buatan ROCAN, yaitu Bagian II dan IV.A.
_TIM_A_PREFIXES = ("I.", "III.")


def _tim_a_rule(item: dict[str, Any]) -> dict[str, Any]:
    return {**item, "method": "rule"}


def _tim_a_llm(item: dict[str, Any]) -> dict[str, Any]:
    entry = TIM_A_CRITERIA[item["display_code"]]
    criterion, pass_criteria = checklist_text(item["display_code"])
    return {
        **item, "method": "llm", "criterion": criterion, "pass_criteria": pass_criteria,
        "evidence_requirements": {
            "tor_sections": entry["tor_sections"], "tim_a_code": entry["tim_a_code"], "bagian": entry["bagian"],
        },
    }


def _tim_b(item: dict[str, Any]) -> dict[str, Any]:
    # Isian ROCAN hanya yang ada di ``ChecklistItemWrite``; jenis pemeriksaan diturunkan, sumber aturan dan petunjuk tidak dipakai.
    item = {key: value for key, value in item.items() if key not in ("inspection_type", "source", "instructions")}
    # Item Bagian II dan IV.A menilai TOR secara keseluruhan sampai ROCAN memilih bagian tertentu.
    return {**item, "tor_sections": [ALL_TOR]} if item["applies_to"] in ("tor", "tor_rab") else item


AI_ITEMS = [_tim_b(item) for item in _WORKBOOK_ITEMS if not item["display_code"].startswith(_TIM_A_PREFIXES)]
BUILTIN_ITEMS = [
    (_tim_a_llm(item) if item["display_code"] in TIM_A_CRITERIA else _tim_a_rule(item))
    for item in _WORKBOOK_ITEMS if item["display_code"].startswith(_TIM_A_PREFIXES)
] + _REFERENCE_BUILTIN_ITEMS

# Ciri dan contoh RO kategori = baris ``s2_kategori`` llm_config.json (EXP05), sama dengan data latih allscreen dan
# dengan isian migration 0021. Kategori cadangan (K4) ikut: baris SISA di prompt memuat ciri dan contohnya.
CATEGORY_TRAITS = {code: [category["trait"]] for code, category in llm_config.S2_CATEGORIES.items()}
CATEGORY_EXAMPLES = {code: category["example"] for code, category in llm_config.S2_CATEGORIES.items()}

CATEGORY_DESCRIPTIONS = {'K1': 'Kategori ini merupakan RO yang bersifat wajib, mengikat, ditetapkan melalui kebijakan penganggaran '
       'nasional, dan harus tetap berjalan secara berkelanjutan. Penilaian terhadap RO pada kategori ini '
       'tidak ditujukan untuk menilai perlu atau tidaknya RO, melainkan untuk memvalidasi kesesuaian ruang '
       'lingkup, kejelasan kebutuhan dasar, dan keterkaitan komponen dengan RO yang diusulkan',
 'K2': 'Kategori ini RO prioritas yang ditetapkan secara resmi oleh Menteri, dan/atau penguatan layanan '
       'esensial. Penilaian RO terhadap kategori ini dilaksanakan secara penuh sesuai parameter penilaian '
       'substansi',
 'K3': 'Kategori ini merupakan RO yang memiliki keterkaitan dengan prioritas pembangunan nasional yang '
       'mendukung tugas fungsi satker, namun tidak memenuhi kriteria Kategori 1 maupun Kategori 2',
 'K4': 'Kategori ini merupakan RO yang tidak memenuhi kriteria Kategori 1, Kategori 2, maupun Kategori 3, '
       'serta tidak memiliki keterkaitan langsung dengan prioritas nasional, tugas dan fungsi satker '
       'pengusul, maupun pencapaian strategis kementerian'}


# ---------------------------------------------------------------------------
# Cara memasukkan
# ---------------------------------------------------------------------------

class ImportFailed(ValueError):
    """Isi skrip atau akun tidak bisa dipakai; pesannya aman ditampilkan."""


@dataclass
class Plan:
    ai: list[ChecklistItemWrite] = field(default_factory=list)
    builtin: list[BuiltinItemInput] = field(default_factory=list)
    # Kode kategori → ciri, contoh RO, dan deskripsi
    traits: dict[str, list[str]] = field(default_factory=dict)
    examples: dict[str, str] = field(default_factory=dict)
    descriptions: dict[str, str] = field(default_factory=dict)


def build_plan(ai_items: list[dict[str, Any]] = AI_ITEMS, builtin_items: list[dict[str, Any]] = BUILTIN_ITEMS,
               traits: dict[str, list[str]] = CATEGORY_TRAITS, examples: dict[str, str] = CATEGORY_EXAMPLES,
               descriptions: dict[str, str] = CATEGORY_DESCRIPTIONS) -> Plan:
    """Periksa isi di atas dengan aturan yang sama dengan API; belum menyentuh database."""
    try:
        return Plan(
            ai=[ChecklistItemWrite(**item) for item in ai_items],
            builtin=[BuiltinItemInput(**item) for item in builtin_items],
            traits={code: CategoryUpdate(name="x", traits=items).traits for code, items in traits.items()},
            examples={code: CategoryUpdate(name="x", example=text).example for code, text in examples.items()},
            descriptions=dict(descriptions),
        )
    except ValidationError as exc:
        raise ImportFailed(f"Isi checklist di skrip tidak valid: {exc.errors()[0]['msg']}") from exc


@dataclass
class Report:
    ai_added: int = 0
    ai_skipped: int = 0
    builtin: Summary = field(default_factory=Summary)
    builtin_added_to_checklist: int = 0
    categories_filled: int = 0
    categories_skipped: int = 0
    disabled: int = 0


def _rocan(db: Session, username: str | None) -> User:
    if username is None:
        # Tanpa --username: dipakai bila hanya ada satu ROCAN aktif, agar tidak salah catat.
        active = db.query(User).filter(User.role == UserRole.ROCAN, User.is_active.is_(True)).limit(2).all()
        if len(active) != 1:
            raise ImportFailed("Ada lebih dari satu akun ROCAN aktif (atau belum ada); sebutkan dengan --username")
        return active[0]
    user = db.query(User).filter(func.lower(User.username) == username.strip().lower()).first()
    if user is None or not user.is_active or user.role != UserRole.ROCAN:
        raise ImportFailed(f"Akun ROCAN aktif dengan username {username!r} tidak ditemukan")
    return user


def _plan_keys(plan: Plan) -> set[tuple[str | None, str | None]]:
    return {(item.display_code, item.criterion) for item in [*plan.ai, *plan.builtin]}


def _fill_categories(db: Session, plan: Plan, report: Report, dry_run: bool, replace: bool) -> None:
    """Isi deskripsi, ciri, dan contoh RO kategori; nama dan jenis dokumen acuan tidak diubah.

    Tanpa ``replace``, hanya isian yang masih kosong yang diisi (mis. deskripsi, karena ciri dan contoh sudah diisi
    migration 0021); isian ROCAN tidak ditimpa. Kategori yang isinya sudah sama dengan isi skrip ini dilewati.
    """
    for category in category_service.list_categories(db):
        traits, example = plan.traits.get(category.code), plan.examples.get(category.code)
        description = plan.descriptions.get(category.code)
        if not traits and not example and not description:
            continue
        if replace:
            description, traits, example = description or category.description, traits or category.traits, example or category.example
        else:
            description, traits, example = category.description or description, category.traits or traits, category.example or example
        wanted = CategoryUpdate(name=category.name, description=description, traits=traits, example=example,
                                reference_types=category.reference_types)
        current = (category.description, category.traits, category.example)
        if (wanted.description, wanted.traits, wanted.example) == current:
            report.categories_skipped += 1
            continue
        if not dry_run:
            category_service.update_category(db, category.code, wanted)
        report.categories_filled += 1


def _replace(db: Session, user, plan: Plan, report: Report, dry_run: bool) -> None:
    """Jadikan isi skrip ini isi utuh checklist: item lain dinonaktifkan."""
    view = service.items_view(db)  # dibaca ulang: sudah memuat item yang baru ditambahkan
    keys = _plan_keys(plan)
    for item in view["items"]:
        if item["screening"] == 1 and item.get("enabled", True) and (item.get("display_code"), item.get("criterion")) not in keys:
            if not dry_run:
                service.set_item_status(db, user, item["item_id"], False)
            report.disabled += 1


def _code(value) -> str:
    return str(value or "").strip().upper()


def _require_no_code_clash(view: dict[str, Any], plan: Plan) -> None:
    """Berhenti sebelum menulis apa pun bila kode skrip sudah dipakai item lain di checklist.

    Item yang sama boleh: item AI dengan kode dan pertanyaan yang sama, atau pemeriksaan
    bawaan dengan kode yang sama. Selain itu (mis. bagian I dan III yang dulu dimasukkan
    sebagai item buatan ROCAN) akan menjadi kode ganda.
    """
    ai = {_code(item.display_code): item.criterion for item in plan.ai}
    builtin = {_code(item.display_code) for item in plan.builtin}
    clashes = []
    for item in view["items"]:
        code = _code(item.get("display_code"))
        if code in builtin and not item.get("builtin"):
            clashes.append(item.get("display_code"))
        elif code in ai and (item.get("builtin") or item.get("criterion") != ai[code]):
            clashes.append(item.get("display_code"))
    if clashes:
        raise ImportFailed(
            "kode berikut sudah dipakai item lain di checklist yang berlaku: " + ", ".join(sorted(set(clashes)))
            + ". Checklist ini kemungkinan diisi dengan versi lama skrip; kosongkan dulu dengan --reset."
        )


@dataclass
class ResetReport:
    versions: int = 0
    builtin_rows: int = 0
    requests: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)


def reset(db: Session, dry_run: bool = False) -> ResetReport:
    """Hapus semua pengajuan, versi checklist, dan pemeriksaan bawaan. Hanya untuk data uji.

    Urutan mengikuti foreign key: hasil review (``run_id`` RESTRICT) lebih dulu, lalu pengajuan
    (run, tahap, dan hasil ekstraksi ikut terhapus lewat CASCADE), lalu versi checklist.
    File PDF dihapus setelah commit.
    """
    report = ResetReport()
    requests = db.query(ReviewRequest).order_by(ReviewRequest.submitted_at).all()
    report.versions = db.query(ChecklistVersion).count()
    report.builtin_rows = db.query(ChecklistBuiltinItem).count()
    report.requests = [f"{request.title} ({request.status.value}, {request.id})" for request in requests]
    report.files = [key for request in requests for key in (request.tor_storage_key, request.rab_storage_key) if key]
    if dry_run:
        return report

    db.execute(delete(HasilReview))
    db.execute(delete(ReviewRequest))
    db.execute(delete(ChecklistVersion))
    db.execute(delete(ChecklistBuiltinItem))
    db.commit()
    db.expire_all()
    storage = get_file_storage_service()
    for key in report.files:
        try:
            storage.delete_file(key)
        except (FileNotFoundError, NotImplementedError):
            pass  # file sudah tidak ada: tidak ada yang perlu dihapus
    return report


def run(db: Session, plan: Plan, username: str | None, dry_run: bool = False, replace: bool = False) -> Report:
    """Masukkan ``plan`` ke checklist yang berlaku. ``dry_run`` hanya menghitung.

    ``replace``: item Screening 1 lain dinonaktifkan dan isi kategori diganti.
    """
    user = _rocan(db, username)
    report = Report()
    view = service.items_view(db)
    _require_no_code_clash(view, plan)
    present = {(item.get("display_code"), item.get("criterion")) for item in view["items"]}

    for item in plan.ai:
        if (item.display_code, item.criterion) in present:
            report.ai_skipped += 1
            continue
        if not dry_run:
            service.create_item(db, user, item)
        report.ai_added += 1

    report.builtin = import_items(db, plan.builtin, dry_run=dry_run, deactivate_missing=False)
    if not dry_run:
        report.builtin_added_to_checklist = service.add_new_builtin_items(db, user)

    _fill_categories(db, plan, report, dry_run, replace)
    if replace:
        _replace(db, user, plan, report, dry_run)
    return report


def run_categories(db: Session, plan: Plan, dry_run: bool = False) -> Report:
    """Ganti isi kategori saja; checklist tidak disentuh."""
    report = Report()
    _fill_categories(db, plan, report, dry_run, replace=True)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Masukkan checklist klien (isi tertulis di skrip ini).")
    parser.add_argument("--username", help="Username ROCAN yang tercatat melakukan impor (opsional bila hanya ada satu)")
    parser.add_argument("--dry-run", action="store_true", help="Tampilkan ringkasan tanpa menyimpan")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--replace", action="store_true",
                      help="Jadikan isi skrip ini isi utuh checklist: item lain dinonaktifkan, isi kategori diganti")
    mode.add_argument("--categories-only", action="store_true",
                      help="Hanya ganti deskripsi dan kriteria kategori; checklist tidak disentuh")
    mode.add_argument("--reset", action="store_true",
                      help="HAPUS semua pengajuan dan semua checklist, lalu isi ulang checklist")
    parser.add_argument("--konfirmasi", action="store_true", help="Wajib untuk --reset tanpa --dry-run")
    args = parser.parse_args(argv)
    if args.reset and not args.dry_run and not args.konfirmasi:
        print("Ditolak: --reset menghapus data. Lihat dulu dengan --reset --dry-run, lalu jalankan dengan --konfirmasi.",
              file=sys.stderr)
        return 2

    db = SessionLocal()
    if args.categories_only:
        try:
            report = run_categories(db, build_plan(), dry_run=args.dry_run)
        except ImportFailed as exc:
            print(f"Gagal: {exc}", file=sys.stderr)
            return 1
        finally:
            db.close()
        print("Uji coba (tidak disimpan):" if args.dry_run else "Selesai:")
        print(f"- Kategori: {report.categories_filled} diganti, {report.categories_skipped} sudah sama (dilewati)")
        return 0
    try:
        plan = build_plan()
        if args.reset:
            # Akun ROCAN dipastikan dulu: bila gagal setelah menghapus, server tertinggal tanpa checklist.
            _rocan(db, args.username)
            removed = reset(db, dry_run=args.dry_run)
            _print_reset(removed, args.dry_run)
            if args.dry_run:
                print(f"Lalu checklist diisi ulang: {len(plan.ai)} item AI dan {len(plan.builtin)} pemeriksaan bawaan.")
                return 0
        report = run(db, plan, args.username, dry_run=args.dry_run, replace=args.replace)
        state = service.items_view(db)
    except ImportFailed as exc:
        print(f"Gagal: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()

    print("Uji coba (tidak disimpan):" if args.dry_run else "Selesai:")
    print(f"- Item AI: {report.ai_added} ditambah, {report.ai_skipped} sudah ada")
    print(f"- Pemeriksaan bawaan: {report.builtin}"
          + ("" if args.dry_run else f"; {report.builtin_added_to_checklist} masuk ke checklist yang berlaku"))
    print(f"- Kategori: {report.categories_filled} diisi, {report.categories_skipped} sudah berisi atau sama (dilewati)")
    if args.replace:
        print(f"- Item lain dinonaktifkan: {report.disabled}")
    if not args.dry_run:
        print("Checklist aktif." if state["is_active"] else f"Checklist belum aktif: {'; '.join(state['missing'])}.")
    return 0


def _print_reset(removed: ResetReport, dry_run: bool) -> None:
    print("Akan dihapus (uji coba, belum ada yang dihapus):" if dry_run else "Dihapus:")
    print(f"- Versi checklist: {removed.versions}")
    print(f"- Pemeriksaan bawaan: {removed.builtin_rows}")
    print(f"- Pengajuan (semua status): {len(removed.requests)}")
    for line in removed.requests:
        print(f"    {line}")
    print(f"- File PDF: {len(removed.files)}")


if __name__ == "__main__":
    sys.exit(main())
