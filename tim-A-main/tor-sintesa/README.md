# Panduan Pipeline Sintesa Dataset TOR Berlabel
 
Dokumen ini adalah ringkasan dari `README.md` teknis yang sudah ada,
ditulis agar anggota tim yang belum mempelajari kode secara langsung tetap
dapat memahami alur kerja pipeline. Untuk instruksi instalasi dan perintah
lengkap, rujuk `README.md` dan `QUICKSTART.md`.
 
## 1. Latar Belakang
 
Dokumen TOR asli jumlahnya terbatas dan bersifat rahasia, sementara
pengujian sistem cek kelengkapan TOR memerlukan banyak contoh dengan label
yang pasti benar. Pipeline ini dibuat untuk menghasilkan dokumen tiruan
(sintetis) dari sejumlah TOR asli yang sudah disensor, sehingga kebutuhan
data dapat dipenuhi tanpa bergantung pada ketersediaan dokumen asli.
 
Dua ketentuan dasar yang berlaku di seluruh pipeline:
 
- Label yang digunakan hanya dua: **LOLOS** dan **REVISI**. Tidak ada
  kategori di antaranya.
- **TIDAK_LENGKAP bukan label**, melainkan salah satu bentuk kerusakan yang
  disuntikkan ke dokumen (isi suatu bagian diganti dengan tulisan tersebut).
  Bentuk kerusakan yang tersedia berjumlah 14 jenis, dijelaskan pada bagian 3.
## 2. Alur Kerja
 
1. **Gerbang sensor** (`check_masking.py`): dokumen TOR asli yang sudah
   disensor diperiksa untuk memastikan tidak ada data pribadi yang tersisa,
   sekaligus memastikan angka dan struktur dokumen tidak ikut disensor,
   karena sebagian besar jenis kerusakan pada bagian 3 bergantung pada
   keduanya.
2. **Strukturisasi**: dokumen yang lolos gerbang sensor diubah menjadi
   bentuk terstruktur (`basis.json`), berupa slot-slot standar (Dasar
   Hukum, Latar Belakang, dan seterusnya) beserta baris-baris RAB.
3. **Injeksi kerusakan** (`generate_demo.py`, mengikuti katalog di
   `injeksi.yaml`): dari satu dokumen basis, dihasilkan sejumlah varian.
   Sebagian dibiarkan bersih (berlabel LOLOS), sebagian lain masing-masing
   diberi satu jenis kerusakan (berlabel REVISI). Berdasarkan pengujian
   yang telah dilakukan, satu dokumen basis menghasilkan 30 varian (15
   LOLOS dan 15 REVISI).
4. **Verifikasi**: hasil generasi diperiksa melalui beberapa lapis —
   `validate.py` untuk pemeriksaan umum (rasio label, duplikasi, kebocoran
   antar-split), `verify_fixtures.py` untuk membuktikan ulang bahwa setiap
   klaim kerusakan benar-benar ada pada data, dan `sampling-blind.csv`
   untuk pengujian oleh anotator manusia, karena lapisan-lapisan sebelumnya
   seluruhnya bersifat otomatis dan belum membuktikan bahwa manusia dapat
   membedakan LOLOS dan REVISI hanya dengan membaca dokumen.
Keluaran akhir berupa berkas `train.jsonl`, `dev.jsonl`, dan `test.jsonl`.
 
## 3. Katalog 14 Jenis Kerusakan
 
Setiap dokumen berlabel REVISI hanya diberi satu jenis kerusakan, agar
sumber kesalahan tetap jelas dan mudah dievaluasi.
 
**Kategori struktural — bagian dokumen hilang atau berubah bentuk**
 
| Kode | Bentuk kerusakan |
|---|---|
| `HAPUS_UNSUR` | Satu bagian (misalnya "Sumber Dana") dihapus seluruhnya, termasuk judulnya. |
| `HAPUS_DASAR_HUKUM` | Judul "Dasar Hukum" tetap ada, tetapi isinya dikosongkan. |
| `HAPUS_KURUN_WAKTU` | Sama seperti HAPUS_UNSUR, khusus pada bagian durasi pelaksanaan. |
| `ISI_PLACEHOLDER` | Isi suatu bagian diganti dengan tulisan "TIDAK_LENGKAP". |
| `URUTAN_UNSUR_TERTUKAR` | Tidak ada bagian yang hilang; posisi dua bagian saling ditukar. |
| `MATA_ANGGARAN_HILANG` | Satu baris pada tabel RAB dihapus, sementara angka total pada narasi dibiarkan tidak berubah, sehingga penjumlahan baris yang tersisa tidak lagi mencapai angka total tersebut. |
 
**Kategori numerik — angka pada RAB yang diubah**
 
| Kode | Bentuk kerusakan |
|---|---|
| `RAB_TOTAL_BEDA_NARASI` | RAB tetap konsisten secara internal, tetapi angka total yang tertulis pada narasi TOR digeser (misalnya RAB tercatat Rp180 juta, narasi menyebut Rp198 juta). |
| `RAB_TIDAK_TERJUMLAH` | Satu baris di dalam tabel RAB diubah nilainya, sehingga penjumlahan seluruh baris tidak sama dengan total yang tertulis. |
| `HARGA_SATUAN_MELEBIHI_PLAFON` | Harga satuan salah satu komponen RAB dinaikkan hingga melampaui batas kewajaran. |
| `KODE_AKUN_TIDAK_VALID` | Kode akun anggaran diganti dengan kode yang tidak terdaftar pada register resmi. |
 
**Kategori teks — pernyataan yang saling bertentangan**
 
| Kode | Bentuk kerusakan |
|---|---|
| `GANTI_SATUAN` | Satuan pada RAB diganti tanpa mengubah angkanya (misalnya "6 bulan" menjadi "6 tahun", dengan harga dan jumlah tetap sama). |
| `INKONSISTENSI_VOLUME` | Narasi menyebutkan volume yang berbeda dengan volume pada RAB. |
| `CACAT_TIPIS_DIGIT` | Selisih angka dibuat sangat kecil (hanya berbeda beberapa ratus rupiah dari total sebenarnya), sebagai uji sensitivitas terhadap kesalahan yang tidak mencolok. |
| `INKONSISTENSI_KURUN_WAKTU` | Durasi yang disebutkan pada satu bagian berbeda dengan bagian lain. |
 
Pada dasarnya, sebagian besar kerusakan di atas mengandalkan pola yang sama:
dua hal yang seharusnya konsisten dibuat berbeda (narasi dengan RAB, total
dengan jumlah baris, satu bagian dengan bagian lain). Hal ini sejalan
dengan cara kerja sistem cek kelengkapan yang akan dilatih atau diuji
menggunakan data ini, yaitu dengan membandingkan, bukan sekadar membaca
satu bagian secara terpisah.
 
## 4. Cakupan terhadap Checklist Resmi
 
Dari 46 baris pemeriksaan pada checklist resmi (Komdigi), tidak seluruhnya
dapat direproduksi melalui mekanisme injeksi kerusakan ini:
 
- 30 baris dapat direproduksi secara penuh.
- 9 baris hanya tercakup sebagian.
- 7 baris sama sekali tidak dapat direproduksi, karena menyangkut kualitas
  substansi (misalnya keterkaitan program dengan RPJMN), bukan kerusakan
  struktural. Bagian ini memerlukan penilaian yang membaca makna dokumen,
  bukan sekadar memeriksa ada-tidaknya suatu unsur.
## 5. Lapisan Pemeriksaan
 
| Lapisan | Yang diperiksa | Bersifat otomatis |
|---|---|---|
| `check_masking.py` | Kebenaran proses penyensoran | Ya |
| `validate.py` | Rasio label, duplikasi, kebocoran antar-split, kesesuaian bentuk data | Ya |
| `verify_fixtures.py` | Pembuktian ulang bahwa setiap klaim kerusakan benar-benar ada pada data | Ya |
| `sampling-blind.csv` dan `sampling-kunci.csv` | Kemampuan anotator manusia membedakan LOLOS dan REVISI | Tidak — memerlukan dua anotator yang mengisi secara independen, kemudian dibandingkan dengan kunci jawaban untuk menghitung Cohen's kappa (target ≥ 0,8); tahap ini masih tercatat sebagai pekerjaan yang belum dilaksanakan |
 
## 6. Daftar Istilah
 
| Istilah | Definisi |
|---|---|
| Basis | Satu dokumen TOR asli yang menjadi sumber pembuatan varian |
| Varian | Satu dokumen hasil generasi, berlabel LOLOS atau REVISI |
| Defect | Satu jenis kerusakan yang disuntikkan ke satu varian |
| Manifest | Catatan rinci mengenai kerusakan yang disuntikkan, berfungsi sebagai kunci jawaban |
| Slot/unsur | Satu bagian standar TOR (Dasar Hukum, Latar Belakang, dan seterusnya) |
| Split | Pembagian data menjadi train/dev/test; wajib dilakukan per basis untuk mencegah kebocoran |
 
## 7. Pekerjaan yang Belum Selesai
 
- Judul resmi untuk slot 09-22 (baru slot 01-08 yang terisi).
- Register kode akun anggaran resmi, saat ini masih bersifat sementara.
- Batas harga satuan berdasarkan Standar Biaya Masukan (SBM) tahun berjalan,
  belum dikalibrasi.
- Anotasi blind oleh dua orang beserta perhitungan Cohen's kappa, belum
  dilaksanakan.
## 8. Referensi Teknis
 
Untuk detail lebih lanjut, rujuk `injeksi.yaml` (katalog kerusakan
lengkap), `masking-policy.yaml` (alasan angka tidak boleh ikut disensor),
`schema.json` (kontrak bentuk data), `peta-checklist-reviu.yaml` (pemetaan
ke checklist resmi), dan `README.md` untuk perintah lengkap.
