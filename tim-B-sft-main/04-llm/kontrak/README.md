# Kontrak JSON pipeline LLM tim B ↔ backend (v1, 2026-11-21)

| File | Arah | Isi |
|---|---|---|
| `registry.schema.json` + `checklist_v1.json` | admin → backend | Daftar checklist S1 (pertanyaan, syarat_lolos, peta_bab, query_retrieval, acuan, operator_jendela) dan kategori S2. Admin cukup menambah entri di sini. |
| `request.schema.json` + `contoh_request.json` | backend/retrieval → LLM | Satu TOR per request: checklist aktif dari registry + evidence (bab TOR, sudah dimasking) + acuan (dengan halaman). |
| `response.schema.json` + `contoh_response.json` | LLM → backend | Per checklist: `lolos`, `alasan`, `saran`, `bukti[{sumber,bagian,isi}]`, `tanda`, `sub`. S2: `kategori` + `sub[{kode,ada}]`. |

Aturan inti:
- Checklist induk (mis. II.B.1) tidak dipanggil ke LLM; hasilnya digabung dari anak dengan `gabung_anak` (AND/OR).
- `evidence: []` berarti bab tidak ditemukan, maka `lolos=false` dengan saran.
- Jendela dibagi oleh pipeline; `operator_jendela` OR = satu jendela lolos cukup, AND = semua jendela harus lolos.
- S2: kategori dicek berurutan, kategori pertama yang `ada` dengan bukti valid dipilih; jika tidak ada, pakai `sisa`.
- Butir yang gagal diproses diberi `lolos: null` dan dicatat di `error` (tidak diam-diam jadi false).
- Penomoran evidence (T1, R1) dan perakitan prompt dilakukan di sisi LLM, bukan backend.

Validasi: `python -c "import json,jsonschema; jsonschema.validate(json.load(open('contoh_request.json')), json.load(open('request.schema.json')))"`.
