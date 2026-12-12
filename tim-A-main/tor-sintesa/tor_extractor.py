"""
# TOR Extractor → Markdown

Pipeline ekstraksi dokumen **Term of Reference (TOR)** dari **DOCX / XLSX / PDF / gambar** menjadi file **`.md`** terstruktur yang siap dipakai oleh checklist engine & model.

Fitur utama:
1. Parser DOCX (`python-docx`) — urutan paragraf/tabel terjaga, sel merge, gambar di badan & di dalam sel tabel, text box, kop (header).
2. Parser XLSX (`openpyxl`) — merged cell, deteksi region tabel per sheet, gambar tertanam.
3. Parser PDF (`pdfplumber` + `PyMuPDF`) — halaman native vs hasil scan, tabel native, gambar tertanam, **penggabungan tabel yang terpotong antar halaman**.
4. Pipeline gambar — OCR teks, tabel bergaris (deteksi grid → OCR per sel), tabel tanpa garis (deteksi kolom dari *whitespace alignment*, tahan terhadap jarak kolom yang tidak seragam), deteksi **tanda tangan**.
5. Markdown converter — heading ternormalisasi + anotasi section kanonik, tabel GFM, penanda halaman & sumber (native/OCR), front-matter statistik.
"""

"""
## 1. Instalasi dependensi
Tesseract adalah binary sistem (bukan pip). Paket bahasa Indonesia (`ind`) sangat disarankan.
"""

"""
## 2. Import & konfigurasi
Semua parameter yang perlu di-*tuning* dikumpulkan di `CFG` (DPI render, bahasa OCR, ambang deteksi tabel/tanda tangan, toleransi merge tabel lintas halaman).
"""

import io, re, os, json, math, datetime
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Tuple

import numpy as np
import cv2
from PIL import Image
import pytesseract
import docx
from docx.oxml.ns import qn
import openpyxl
import pdfplumber
import pymupdf  # PyMuPDF

# Lokasi binary Tesseract. Kosongkan ("") untuk memakai tesseract dari PATH
# (Linux/macOS, atau Windows yang sudah add-to-PATH). Modul tetap bisa di-import
# tanpa Tesseract: fitur OCR nonaktif, parser DOCX/XLSX/PDF-native tetap jalan.
TESSERACT_CMD = ""   # Windows tanpa PATH: r"C:\Program Files\Tesseract-OCR\tesseract.exe"
if TESSERACT_CMD:
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD

def _detect_ocr_lang() -> str:
    """Deteksi bahasa OCR tersedia; None kalau binary tidak ada."""
    try:
        langs = set(pytesseract.get_languages(config=""))
        return "ind+eng" if "ind" in langs else ("eng" if langs else None)
    except Exception:
        return None

_OCR_LANG = _detect_ocr_lang()

CFG = {
    "ocr_lang": _OCR_LANG,        # None = OCR nonaktif (binary tidak ditemukan)
    "render_dpi": 200,            # render halaman PDF untuk crop gambar / cek tanda tangan
    "scan_dpi": 300,              # render halaman hasil scan untuk OCR
    "scanned_min_chars": 40,      # < ini karakter native → halaman dianggap scan
    "min_image_px": 40,           # abaikan gambar lebih kecil (ikon, bullet)
    "ocr_min_conf": 45,           # confidence minimal kata dari Tesseract
    "cell_pad": 3,                # inset crop sel agar garis tabel tidak ikut ter-OCR
    "borderless_min_rows": 3,     # minimal baris agar dianggap tabel tanpa garis
    "xpage_bottom": 0.70,         # tabel dianggap 'menyentuh bawah halaman' jika bottom > 70%
    "xpage_top": 0.30,            # ... dan lanjutan 'di atas halaman berikutnya' jika top < 30%
    "xpage_col_tol": 0.04,        # toleransi posisi kolom (proporsi lebar halaman)
    "sig_ink_min": 0.0008, "sig_ink_max": 0.30,   # rasio tinta tanda tangan (longgar; kalibrasi pakai debug cell)
    # gerbang mutu OCR — di bawah ambang ini teks OCR dibuang & gambar disimpan sebagai aset
    "ocr_min_mean_conf": 60, "ocr_min_long_words": 5, "ocr_max_junk_ratio": 0.35,
    "chart_score_min": 0.5,       # ambang klasifikasi gambar sebagai grafik
    "asset_subdir": "assets",     # output_md/assets/<nama_dokumen>/pXX_kindNN.png
}
print("OCR:", ("aktif, lang=" + CFG["ocr_lang"]) if CFG["ocr_lang"] else "NONAKTIF (tesseract tidak ditemukan — jalur DOCX/XLSX/PDF-native tetap jalan)")

"""
## 3. Model data
Setiap dokumen diubah menjadi daftar `Block` berurutan (heading, paragraph, table, signature, image). Semua parser menghasilkan struktur yang sama sehingga post-processing & konversi markdown cukup ditulis sekali. `bbox` dinormalisasi 0–1 terhadap ukuran halaman (dipakai untuk logika tabel lintas halaman).
"""

@dataclass
class Block:
    kind: str                      # heading | paragraph | table | signature | image
    text: str = ""
    level: int = 0                 # level heading
    rows: List[List[str]] = field(default_factory=list)
    page: Optional[int] = None
    bbox: Optional[Tuple[float, float, float, float]] = None   # (x0, top, x1, bottom) normalized
    source: str = "native"         # native | ocr
    meta: dict = field(default_factory=dict)

@dataclass
class ParsedDoc:
    path: str
    doc_type: str
    blocks: List[Block] = field(default_factory=list)
    meta: dict = field(default_factory=dict)

"""
## 4. Utilitas teks & kamus section TOR
- `clean()` merapikan whitespace/karakter aneh hasil OCR.
- `SECTION_PATTERNS` memetakan variasi penulisan ke nama section kanonik sesuai checklist (dipakai untuk anotasi `<!-- section: ... -->`, bukan untuk menilai).
- `heading_info()` menentukan apakah sebuah baris adalah heading & levelnya (dari style DOCX, penomoran `A.` / `I.` / `1.` / `a.`, atau huruf kapital + cocok section).
"""

def clean(s) -> str:
    if s is None: return ""
    s = str(s).replace("\u00a0", " ").replace("\u200b", "").replace("\t", " ")
    s = re.sub(r"[ ]{2,}", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()

SECTION_PATTERNS = [   # urutan: yang lebih spesifik dulu
    ("Indikator Kinerja Program",       r"indikator\s+kinerja\s+program|\bikp\b"),
    ("Indikator Kinerja Kegiatan",      r"indikator\s+kinerja\s+kegiatan|\bikk\b"),
    ("Sasaran Program",                 r"sasaran\s+program"),
    ("Sasaran Kegiatan",                r"sasaran\s+kegiatan"),
    ("Klasifikasi Rincian Output",      r"klasifikasi\s+rincian\s+output|\bkro\b"),
    ("Volume Rincian Output",           r"volume\s+(rincian\s+)?output|volume\s+ro\b"),
    ("Satuan Rincian Output",           r"satuan\s+(rincian\s+)?output|satuan\s+ro\b"),
    ("Rincian Output",                  r"rincian\s+output|^\W*ro\W*$"),
    ("Kementerian/Lembaga",             r"kementerian\s*/\s*lembaga|kementerian\s+negara\s*/\s*lembaga"),
    ("Unit Eselon I/II",                r"unit\s+eselon|eselon\s+i"),
    ("Program",                         r"^\W*program\b"),
    ("Kegiatan",                        r"^\W*kegiatan\b"),
    ("Latar Belakang",                  r"latar\s+belakang"),
    ("Dasar Hukum",                     r"dasar\s+hukum"),
    ("Gambaran Umum",                   r"gambaran\s+umum"),
    ("Penerima Manfaat",                r"penerima\s+manfaat"),
    ("Strategi Pencapaian Keluaran",    r"strategi\s+pencapaian"),
    ("Metode Pelaksanaan",              r"metode\s+pelaksanaan"),
    ("Tahapan dan Waktu Pelaksanaan",   r"tahapan(\s+dan)?\s+waktu|tahapan\s+pelaksanaan|jadwal\s+pelaksanaan"),
    ("Kurun Waktu Pencapaian Keluaran", r"kurun\s+waktu"),
    ("Biaya yang Diperlukan",           r"biaya\s+yang\s+diperlukan|rincian\s+anggaran\s+biaya|\brab\b"),
    ("Manajemen Risiko",                r"manajemen\s+risiko|manajemen\s+resiko"),
    ("Penanggung Jawab",                r"penanggung\s*jawab"),
    ("NIP",                             r"\bnip\b"),
]
_SEC_RE = [(name, re.compile(p, re.I)) for name, p in SECTION_PATTERNS]
NARRATIVE_SECTIONS = {"Latar Belakang", "Dasar Hukum", "Gambaran Umum", "Penerima Manfaat",
    "Strategi Pencapaian Keluaran", "Metode Pelaksanaan", "Tahapan dan Waktu Pelaksanaan",
    "Kurun Waktu Pencapaian Keluaran", "Biaya yang Diperlukan", "Manajemen Risiko"}

def match_section(text: str) -> Optional[str]:
    t = clean(text)
    for name, rx in _SEC_RE:
        if rx.search(t): return name
    return None

NUM_RE = re.compile(r"^\s*(?P<num>([IVX]{1,5}|[A-Z]|\d{1,2}(\.\d{1,2})*|[a-z]))[\.\)]\s+(?P<rest>.+)$")

def heading_info(text: str, style: str = "") -> Optional[int]:
    """Return level heading (1-4) atau None."""
    t = clean(text)
    if not t or len(t) > 90 or t.endswith((";", ",")): return None
    m = re.match(r"heading\s*(\d)", style or "", re.I)
    if m: return min(int(m.group(1)) + 1, 4)
    if (style or "").lower() == "title": return 1
    sec = match_section(t)
    nm = NUM_RE.match(t)
    if nm and sec in NARRATIVE_SECTIONS and len(nm.group("rest")) < 60:
        num = nm.group("num")
        if re.fullmatch(r"[IVX]+|[A-Z]", num): return 2
        if re.fullmatch(r"\d+(\.\d+)*", num): return 3 if "." not in num else 4
        return 4
    if sec in NARRATIVE_SECTIONS and len(t) < 50 and (t.isupper() or t.rstrip(":").istitle()):
        return 2
    if t.isupper() and len(t.split()) <= 8 and re.search(r"(TERM OF REFERENCE|KERANGKA ACUAN|\bTOR\b|\bKAK\b)", t):
        return 1
    return None

"""
## 5. Pra-pemrosesan gambar
Konversi PIL ↔ OpenCV, *upscale* gambar kecil (OCR jauh lebih akurat di ~300 DPI), grayscale, koreksi kemiringan (*deskew*) ringan, dan binarisasi adaptif (tahan terhadap scan yang pencahayaannya tidak rata).
"""

def pil_to_gray(img: Image.Image) -> np.ndarray:
    if img.mode in ("RGBA", "LA", "P"):
        bg = Image.new("RGB", img.size, "white")
        img = img.convert("RGBA"); bg.paste(img, mask=img.split()[-1]); img = bg
    return cv2.cvtColor(np.array(img.convert("RGB")), cv2.COLOR_RGB2GRAY)

def upscale(gray: np.ndarray, min_width=1600) -> np.ndarray:
    h, w = gray.shape
    if w < min_width:
        f = min(3.0, min_width / w)
        gray = cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
    return gray

def binarize_inv(gray: np.ndarray) -> np.ndarray:
    """Tinta = 255, latar = 0."""
    blur = cv2.GaussianBlur(gray, (3, 3), 0)
    return cv2.adaptiveThreshold(blur, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)

def deskew(gray: np.ndarray, max_angle=5.0, step=0.2) -> np.ndarray:
    """Cari sudut yang memaksimalkan variansi proyeksi baris (independen versi OpenCV)."""
    small = cv2.resize(gray, None, fx=0.35, fy=0.35) if gray.shape[1] > 1200 else gray
    inv = binarize_inv(small)
    if (inv > 0).mean() < 0.002: return gray
    h, w = inv.shape; best, best_a = -1, 0.0
    for a in np.arange(-max_angle, max_angle + 1e-6, step):
        M = cv2.getRotationMatrix2D((w / 2, h / 2), a, 1.0)
        rot = cv2.warpAffine(inv, M, (w, h), flags=cv2.INTER_NEAREST, borderValue=0)
        v = np.var(rot.sum(1, dtype=np.float64))
        if v > best: best, best_a = v, a
    if abs(best_a) < 0.3: return gray
    H, W = gray.shape
    M = cv2.getRotationMatrix2D((W / 2, H / 2), best_a, 1.0)
    return cv2.warpAffine(gray, M, (W, H), flags=cv2.INTER_CUBIC, borderValue=255)

def prep(img: Image.Image) -> np.ndarray:
    return deskew(upscale(pil_to_gray(img)))

"""
## 5b. Manajemen aset gambar
Gambar yang tidak bisa dijadikan teks (grafik, tabel gambar yang gagal OCR) disimpan ke `output_md/assets/<nama_dokumen>/` dan direferensikan dengan path relatif dari file `.md`, sehingga urutan informasi tidak hilang.
- Nama file deterministik `p{halaman}_{jenis}{urut}.png` → hasil ekstraksi ulang bisa di-*diff*.
- Dedup berbasis hash isi gambar → kop surat/logo yang berulang di tiap halaman hanya disimpan sekali.
"""

import hashlib

class AssetManager:
    def __init__(self, doc_stem: str, out_dir: str = "output_md", sub: str = None):
        sub = sub or CFG["asset_subdir"]
        self.rel_base = f"{sub}/{re.sub(r'[^A-Za-z0-9_.-]', '_', doc_stem)}"
        self.dir = Path(out_dir) / self.rel_base
        self.dir.mkdir(parents=True, exist_ok=True)
        self._by_hash, self._n, self.saved = {}, {}, []

    def save(self, img: Image.Image, page: Optional[int] = None, kind: str = "img") -> str:
        buf = io.BytesIO(); img.convert("RGB").save(buf, "PNG", optimize=True)
        data = buf.getvalue(); h = hashlib.md5(data).hexdigest()
        if h in self._by_hash: return self._by_hash[h]          # logo/kop berulang → 1 file
        p = int(page or 0); self._n[p] = self._n.get(p, 0) + 1
        name = f"p{p:02d}_{kind}{self._n[p]:02d}.png"
        (self.dir / name).write_bytes(data)
        rel = f"{self.rel_base}/{name}"
        self._by_hash[h] = rel; self.saved.append(rel)
        return rel

_ASSETS: Optional[AssetManager] = None      # di-set oleh extract_to_markdown()

def save_asset(img, page=None, kind="img") -> Optional[str]:
    try:
        return _ASSETS.save(img, page, kind) if _ASSETS is not None else None
    except Exception:
        return None

"""
## 6. OCR tingkat kata
`ocr_words()` memanggil `image_to_data` dan mengembalikan kata + bounding box + confidence. `words_to_lines()` mengelompokkan kata menjadi baris berdasarkan tumpang-tindih vertikal (lebih stabil daripada nomor baris Tesseract untuk layout campuran).
"""

def ocr_words(gray: np.ndarray, psm=11, min_conf=None):
    if CFG["ocr_lang"] is None:          # Tesseract tidak tersedia -> jangan crash
        return []
    min_conf = CFG["ocr_min_conf"] if min_conf is None else min_conf
    d = pytesseract.image_to_data(gray, lang=CFG["ocr_lang"], config=f"--psm {psm}",
                                  output_type=pytesseract.Output.DICT)
    out = []
    for i, t in enumerate(d["text"]):
        t = clean(t)
        try: conf = float(d["conf"][i])
        except: conf = -1
        if t and conf >= min_conf:
            out.append({"text": t, "x0": d["left"][i], "y0": d["top"][i],
                        "x1": d["left"][i] + d["width"][i], "y1": d["top"][i] + d["height"][i], "conf": conf})
    return out

def words_to_lines(words):
    words = sorted(words, key=lambda w: ((w["y0"] + w["y1"]) / 2, w["x0"]))
    lines = []
    for w in words:
        cy, h = (w["y0"] + w["y1"]) / 2, w["y1"] - w["y0"]
        for ln in lines:
            if abs(ln["cy"] - cy) < 0.6 * max(h, ln["h"]):
                ln["words"].append(w); ln["cy"] = (ln["cy"] * (len(ln["words"]) - 1) + cy) / len(ln["words"])
                ln["h"] = max(ln["h"], h); break
        else:
            lines.append({"cy": cy, "h": h, "words": [w]})
    for ln in lines:
        ln["words"].sort(key=lambda w: w["x0"])
        ln["y0"] = min(w["y0"] for w in ln["words"]); ln["y1"] = max(w["y1"] for w in ln["words"])
        ln["x0"] = min(w["x0"] for w in ln["words"]); ln["x1"] = max(w["x1"] for w in ln["words"])
        ln["text"] = " ".join(w["text"] for w in ln["words"])
    return sorted(lines, key=lambda l: l["y0"])

def lines_to_text(lines) -> str:
    """Gabungkan baris OCR jadi paragraf; jarak vertikal besar = paragraf baru."""
    if not lines: return ""
    med_h = np.median([l["h"] for l in lines]) or 10
    out, prev = [], None
    for l in lines:
        if prev is not None and (l["y0"] - prev["y1"]) > 0.9 * med_h: out.append("\n\n")
        elif prev is not None: out.append("\n")
        out.append(l["text"]); prev = l
    return clean("".join(out))

"""
## 7. Tabel bergaris dalam gambar (grid → OCR per sel)
Kandidat yang hanya punya 2 garis horizontal, atau yang bagian dalamnya terisi warna penuh, dibuang — itu ciri batang grafik, bukan sel tabel.

Masalah OCR biasa pada gambar tabel adalah jarak kolom yang tidak konsisten sehingga teks antar kolom tercampur. Solusinya: **garis horizontal & vertikal dideteksi dengan morfologi**, posisi garis di-*cluster* menjadi grid, lalu **piksel garis dihapus**, lalu **setiap sel di-crop dan di-OCR sendiri-sendiri** (`--psm 6`). Sel yang tidak punya garis pemisah vertikal diperlakukan sebagai *merged cell* (colspan).
"""

def sat_mask(img: Image.Image, shape) -> np.ndarray:
    """Mask area berwarna jenuh (batang/pie/area grafik); hitam-putih → hampir kosong."""
    rgb = np.array(img.convert("RGB"))
    if rgb.shape[:2] != tuple(shape): rgb = cv2.resize(rgb, (shape[1], shape[0]))
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    m = ((hsv[:, :, 1] > 70) & (hsv[:, :, 2] > 60)).astype(np.uint8) * 255
    return cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))

def _cluster_positions(vals, tol):
    vals = sorted(vals); groups = []
    for v in vals:
        if groups and v - groups[-1][-1] <= tol: groups[-1].append(v)
        else: groups.append([v])
    return [int(np.mean(g)) for g in groups]

def find_grid_tables(gray: np.ndarray, color_mask: Optional[np.ndarray] = None):
    inv = binarize_inv(gray); H, W = inv.shape
    horiz = cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(25, W // 40), 1)))
    vert  = cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(25, H // 50))))
    horiz = cv2.dilate(horiz, np.ones((3, 3), np.uint8)); vert = cv2.dilate(vert, np.ones((3, 3), np.uint8))
    grid = cv2.bitwise_or(horiz, vert)
    line_mask = cv2.dilate(grid, np.ones((3, 3), np.uint8))
    cnts, _ = cv2.findContours(grid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    tables = []
    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        if w < W * 0.2 or h < 40: continue
        hz, vt = horiz[y:y + h, x:x + w], vert[y:y + h, x:x + w]
        ys = [y + r for r in np.where(hz.sum(1) > 0.5 * 255 * w)[0]]
        xs = [x + cc for cc in np.where(vt.sum(0) > 0.5 * 255 * h * 0.3)[0]]
        # garis vertikal tidak selalu full-height → pakai kontur vertikal individual
        vc, _ = cv2.findContours(vt, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        xs += [x + cv2.boundingRect(v)[0] + cv2.boundingRect(v)[2] // 2 for v in vc if cv2.boundingRect(v)[3] > 15]
        hc, _ = cv2.findContours(hz, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        ys += [y + cv2.boundingRect(v)[1] + cv2.boundingRect(v)[3] // 2 for v in hc if cv2.boundingRect(v)[2] > w * 0.3]
        ys, xs = _cluster_positions(ys, 8), _cluster_positions(xs, 8)
        if len(ys) < 3 or len(xs) < 3:      # tabel butuh >=2 baris & >=2 kolom;
            continue                        # batang grafik hanya punya 2 garis horizontal
        if color_mask is not None and (color_mask[y:y + h, x:x + w] > 0).mean() > 0.5:
            continue                        # area terisi warna penuh → batang grafik, bukan sel tabel
        tables.append({"bbox": (x, y, x + w, y + h), "ys": ys, "xs": xs})
    return tables, vert, line_mask

def ocr_cell(gray, x0, y0, x1, y1) -> str:
    if CFG["ocr_lang"] is None:          # tanpa OCR: sel dianggap kosong
        return ""
    p = CFG["cell_pad"]
    crop = gray[max(0, y0 + p):max(0, y1 - p), max(0, x0 + p):max(0, x1 - p)]
    if crop.size == 0 or crop.shape[0] < 8 or crop.shape[1] < 8: return ""
    if (binarize_inv(crop) > 0).mean() < 0.003: return ""          # sel kosong
    crop = cv2.copyMakeBorder(crop, 10, 10, 10, 10, cv2.BORDER_CONSTANT, value=255)
    txt = pytesseract.image_to_string(crop, lang=CFG["ocr_lang"], config="--psm 6")
    return clean(txt).replace("\n", " ")

def grid_to_rows(gray, t, vert_mask):
    ys, xs = t["ys"], t["xs"]; rows = []
    for r in range(len(ys) - 1):
        y0, y1 = ys[r], ys[r + 1]
        if y1 - y0 < 10: continue
        row, c = [], 0
        while c < len(xs) - 1:
            c_end = c + 1
            # merge sel ke kanan selama tidak ada garis vertikal pemisah di band baris ini
            while c_end < len(xs) - 1:
                xb = xs[c_end]; band = vert_mask[y0 + 3:y1 - 3, max(0, xb - 4):xb + 4]
                if band.size and (band > 0).mean() > 0.3: break
                c_end += 1
            txt = ocr_cell(gray, xs[c], y0, xs[c_end], y1)
            row.append(txt); row.extend([""] * (c_end - c - 1)); c = c_end
        if any(row): rows.append(row)
    return rows

"""
## 8. Tabel tanpa garis dalam gambar (deteksi kolom via *whitespace alignment*)
Untuk tabel tanpa garis, batas kolom **tidak diasumsikan dari jarak tetap**. Setiap kata memproyeksikan rentang x-nya ke histogram "cakupan"; celah vertikal yang **konsisten kosong di hampir semua baris** menjadi batas kolom. Karena batasnya diturunkan dari keselarasan global, jarak antar kolom yang berbeda-beda tidak masalah. Baris yang kolom pertamanya kosong dianggap lanjutan teks (wrap) dari baris sebelumnya.
"""

def borderless_table(lines, img_w):
    """Return (rows, idx_start, idx_end) atau None."""
    if len(lines) < CFG["borderless_min_rows"]: return None
    char_w = np.median([(w["x1"] - w["x0"]) / max(1, len(w["text"])) for l in lines for w in l["words"]])
    min_gap = max(2.5 * char_w, img_w * 0.012)
    cover = np.zeros(img_w + 1, np.int32)
    for l in lines:
        for w in l["words"]: cover[w["x0"]:w["x1"]] += 1
    allow = int(0.08 * len(lines))            # toleransi baris judul yang melintasi celah
    x_min = min(l["x0"] for l in lines); x_max = max(l["x1"] for l in lines)
    gaps, start = [], None
    for x in range(x_min, x_max):
        if cover[x] <= allow:
            start = x if start is None else start
        else:
            if start is not None and x - start >= min_gap: gaps.append((start + x) // 2)
            start = None
    if not gaps: return None
    bounds = [x_min - 1] + gaps + [x_max + 1]
    ncol = len(bounds) - 1
    rows, multi = [], 0
    for l in lines:
        cells = [""] * ncol
        for w in l["words"]:
            cx = (w["x0"] + w["x1"]) / 2
            ci = max(0, min(ncol - 1, int(np.searchsorted(bounds, cx) - 1)))
            cells[ci] = (cells[ci] + " " + w["text"]).strip()
        if sum(bool(c) for c in cells) >= 2: multi += 1
        rows.append(cells)
    if multi < CFG["borderless_min_rows"] or multi / len(rows) < 0.5: return None
    merged = []                                         # gabung baris wrap
    for r in rows:
        if merged and not r[0] and sum(bool(c) for c in r) <= max(1, ncol // 2):
            merged[-1] = [(a + " " + b).strip() for a, b in zip(merged[-1], r)]
        else:
            merged.append(r)
    return merged

"""
## 8b. Klasifikasi gambar & gerbang mutu OCR
Sebelum OCR dijalankan, gambar diklasifikasi dulu: **grafik** dikenali dari blok warna jenuh yang besar, pasangan garis sumbu (horizontal di bawah + vertikal di kiri) tanpa grid tertutup, kerapatan teks yang rendah, dan **sinyal leksikal** dari label hasil OCR (kata seperti *gantt*, *grafik*, *diagram*, atau deretan ≥4 nama bulan yang menandakan sumbu waktu). Grafik tidak dilewatkan ke jalur OCR-per-sel yang memang dirancang untuk tabel.

Setelah OCR, `ocr_quality()` menilai hasilnya dari rata-rata *confidence*, jumlah kata bermakna (≥3 huruf), dan rasio token sampah. Jika gagal, teksnya dibuang dan gambarnya disimpan sebagai aset — lebih baik tidak ada teks daripada teks berantakan yang menyesatkan model.
"""

def ocr_quality(words) -> dict:
    txt = [w["text"] for w in words]
    long_w = [t for t in txt if len(t) >= 3 and re.search(r"[A-Za-z]", t)]
    junk = [t for t in txt if not re.search(r"[A-Za-z0-9]", t)]
    conf = float(np.mean([w["conf"] for w in words])) if words else 0.0
    q = {"n_words": len(txt), "n_long": len(long_w), "mean_conf": round(conf, 1),
         "junk_ratio": round(len(junk) / max(1, len(txt)), 2)}
    q["ok"] = (q["mean_conf"] >= CFG["ocr_min_mean_conf"] and q["n_long"] >= CFG["ocr_min_long_words"]
               and q["junk_ratio"] <= CFG["ocr_max_junk_ratio"])
    return q

def text_quality(text: str) -> dict:
    """Gerbang untuk teks tanpa confidence (mis. gabungan sel tabel OCR)."""
    t = clean(text); toks = t.split()
    long_w = [x for x in toks if len(x) >= 3 and re.search(r"[A-Za-z]", x)]
    alnum = sum(c.isalnum() or c.isspace() for c in t) / max(1, len(t))
    q = {"n_long": len(long_w), "alnum_ratio": round(alnum, 2)}
    q["ok"] = len(long_w) >= 3 and alnum >= 0.6
    return q

CHART_LEX_RE = re.compile(r"gantt|grafik|chart|diagram|bagan|timeline|kurva|sumbu|axis|persentase|\(%\)", re.I)
MONTH_RE = re.compile(r"\b(jan|feb|mar|apr|mei|may|jun|jul|agu|aug|sep|okt|oct|nov|des|dec)\w*\b", re.I)

def chart_score(img: Image.Image, gray: np.ndarray, has_grid_table: bool,
                ocr_text: str = "", mask: Optional[np.ndarray] = None) -> Tuple[float, dict]:
    sat = mask if mask is not None else sat_mask(img, gray.shape)
    n, _, stats, _ = cv2.connectedComponentsWithStats(sat, 8)
    blobs = [i for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] > 0.004 * sat.size]
    H, W = gray.shape
    inv = binarize_inv(gray)
    hz = cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(25, W // 3), 1)))
    vt = cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(25, H // 3))))
    axis_x = hz[int(H * 0.55):, :].sum() > 0          # garis panjang di paruh bawah
    axis_y = vt[:, :int(W * 0.45)].sum() > 0          # garis panjang di sisi kiri
    ink_ratio = float((inv > 0).mean())
    d = {"color_ratio": round(float((sat > 0).mean()), 4), "blobs": len(blobs),
         "axis": bool(axis_x and axis_y), "ink": round(ink_ratio, 4)}
    sc = 0.0
    if d["color_ratio"] > 0.015: sc += 0.30
    if len(blobs) >= 3: sc += 0.30
    if d["axis"] and not has_grid_table: sc += 0.25
    if ink_ratio < 0.12: sc += 0.15                   # grafik = banyak ruang kosong
    months = len(set(m.group(0)[:3].lower() for m in MONTH_RE.finditer(ocr_text)))
    if CHART_LEX_RE.search(ocr_text) or months >= 4:  # judul/label khas grafik & sumbu waktu
        sc += 0.25; d["lexical"] = True
    if has_grid_table: sc -= 0.35                     # grid tertutup → lebih mungkin tabel
    return round(min(1.0, max(0.0, sc)), 2), d

"""
## 9. Deteksi tanda tangan
Dua strategi:
1. **`signature_score()`** untuk gambar mandiri — tanda tangan punya rasio tinta rendah-sedang, hampir tidak ada kata ber-confidence tinggi, dan goresan panjang melengkung (komponen terhubung besar dengan *solidity* rendah).
2. **`signature_near_nip()`** untuk halaman scan / halaman penuh — cari kata "NIP", ambil area di atasnya (tempat nama & tanda tangan), buang kotak kata hasil OCR, lalu ukur sisa tinta. Tinta signifikan tanpa teks = coretan tanda tangan/stempel.
Selain itu, di post-processing, gambar tanpa teks yang posisinya di antara "Penanggung Jawab" dan "NIP" otomatis dianggap tanda tangan.
"""

def signature_score(gray: np.ndarray, words=None, detail=None) -> float:
    inv = binarize_inv(gray); H, W = inv.shape
    ink = (inv > 0).mean()
    if detail is not None: detail["ink"] = round(float(ink), 5)
    if not (CFG["sig_ink_min"] <= ink <= CFG["sig_ink_max"]): return 0.0
    words = ocr_words(gray, psm=11, min_conf=70) if words is None else [w for w in words if w["conf"] >= 70]
    real_words = [w for w in words if len(w["text"]) >= 3 and w["text"].isalpha()]
    n, lab, stats, _ = cv2.connectedComponentsWithStats(inv, 8)
    big = [i for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] > 0.0015 * H * W]
    curvy = 0
    for i in big:
        x, y, w, h, area = stats[i]
        if w > 0.1 * W and area / max(1, w * h) < 0.35: curvy += 1   # goresan panjang, tidak padat
    score = 0.0
    score += 0.4 if len(real_words) <= 2 else (0.1 if len(real_words) <= 5 else 0)
    score += min(0.4, 0.2 * curvy)
    score += 0.2 if 1.0 <= W / max(1, H) <= 8 else 0
    if detail is not None: detail.update({"words": len(real_words), "strokes": curvy})
    return round(score, 2)

def signature_near_nip(gray: np.ndarray, words) -> Optional[dict]:
    """words: list kata dalam koordinat piksel gray (dari OCR atau pdfplumber yang di-scale)."""
    H, W = gray.shape
    nips = [w for w in words if re.fullmatch(r"nip\.?:?", w["text"].lower())]
    if not nips: return None
    inv = binarize_inv(gray)
    for nip in nips:
        lh = max(12, nip["y1"] - nip["y0"])
        y1 = max(0, nip["y0"] - int(0.8 * lh)); y0 = max(0, nip["y0"] - int(7 * lh))
        x0 = max(0, nip["x0"] - int(0.10 * W)); x1 = min(W, nip["x0"] + int(0.45 * W))
        region = inv[y0:y1, x0:x1].copy()
        if region.size == 0: continue
        for w in words:   # hapus kotak teks
            if w["y1"] > y0 and w["y0"] < y1 and w["x1"] > x0 and w["x0"] < x1:
                region[max(0, w["y0"] - y0 - 2):w["y1"] - y0 + 2, max(0, w["x0"] - x0 - 2):w["x1"] - x0 + 2] = 0
        region = cv2.morphologyEx(region, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))   # buang noise
        ink = (region > 0).mean()
        if ink > 0.006:
            return {"ink_ratio": round(float(ink), 4), "method": "ink_above_nip"}
    return None

"""
## 9b. Ekstraksi chart native (DOCX/XLSX)
Chart yang dibuat langsung di Word/Excel **menyimpan datanya dalam XML**, lengkap dengan nilai *cached*-nya — jadi tidak perlu OCR sama sekali dan angkanya eksak. Yang dibaca: jenis chart (`c:barChart`, `c:lineChart`, …), judul (`c:title//a:t`), nama seri (`c:ser/c:tx`), kategori (`c:cat`), dan nilai (`c:val`/`c:yVal`).

Hasilnya dijadikan **tabel markdown**, bukan kalimat deskriptif, karena LLM jauh lebih akurat membaca tabel. Untuk XLSX, referensi sel chart (`Sheet1!$B$2:$B$5`) di-resolve langsung ke nilai di sheet.
"""

from lxml import etree

CNS = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
ANS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
CHART_RT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart"
CHART_TYPES = {"barChart": "batang", "bar3DChart": "batang", "lineChart": "garis", "line3DChart": "garis",
               "pieChart": "pie", "pie3DChart": "pie", "doughnutChart": "donat", "areaChart": "area",
               "area3DChart": "area", "scatterChart": "scatter", "bubbleChart": "bubble",
               "radarChart": "radar", "stockChart": "stock", "ofPieChart": "pie"}

def _fmt_num(v):
    if v is None: return ""
    try:
        f = float(v)
        if f.is_integer(): return f"{int(f):,}".replace(",", ".")
        return f"{f:,.2f}".replace(",", "~").replace(".", ",").replace("~", ".")
    except (TypeError, ValueError):
        return clean(v)

def _pts(container) -> List[str]:
    """Ambil c:pt terurut idx dari cache/literal (numCache, strCache, numLit, strLit)."""
    if container is None: return []
    pts = {}
    for pt in container.iter(CNS + "pt"):
        v = pt.find(CNS + "v")
        if v is not None: pts[int(pt.get("idx", "0"))] = clean(v.text)
    return [pts.get(i, "") for i in range(max(pts) + 1)] if pts else []

def parse_chart_xml(blob: bytes) -> dict:
    root = etree.fromstring(blob)
    plot = root.find(f".//{CNS}plotArea"); ctype = "grafik"
    if plot is not None:
        for ch in plot:
            if ch.tag.split("}")[-1] in CHART_TYPES: ctype = CHART_TYPES[ch.tag.split("}")[-1]]; break
    title_el = root.find(f".//{CNS}title")
    title = clean(" ".join(x.text or "" for x in title_el.iter(ANS + "t"))) if title_el is not None else ""
    cats, series = [], []
    for ser in root.iter(CNS + "ser"):
        name = " ".join(_pts(ser.find(CNS + "tx"))).strip() or f"Seri {len(series) + 1}"
        cat = ser.find(CNS + "cat") if ser.find(CNS + "cat") is not None else ser.find(CNS + "xVal")
        val = ser.find(CNS + "val") if ser.find(CNS + "val") is not None else ser.find(CNS + "yVal")
        cc, vv = _pts(cat), [_fmt_num(x) for x in _pts(val)]
        if len(cc) > len(cats): cats = cc
        series.append({"name": clean(name), "values": vv})
    return {"type": ctype, "title": title, "categories": cats, "series": series}

def chart_to_block(chart: dict, chart_source: str, page=None, asset=None) -> Block:
    rows = []
    if any(s["values"] for s in chart["series"]):
        n = max(len(s["values"]) for s in chart["series"])
        cats = (chart["categories"] + [""] * n)[:n] if chart["categories"] else [f"Kategori {i+1}" for i in range(n)]
        rows = [["Kategori"] + [s["name"] for s in chart["series"]]]
        rows += [[cats[i]] + [(s["values"][i] if i < len(s["values"]) else "") for s in chart["series"]]
                 for i in range(n)]
    meta = {"chart_type": chart.get("type", "grafik"), "title": chart.get("title", ""), "chart_source": chart_source}
    if asset: meta["asset"] = asset
    if chart.get("error"): meta["error"] = chart["error"]
    return Block("chart", rows=rows, page=page, meta=meta)

def docx_charts(el, part) -> List[dict]:
    """Chart native yang direferensikan sebuah elemen DOCX (w:p / w:tbl)."""
    out = []
    for ch in el.iter(CNS + "chart"):
        rid = ch.get(qn("r:id"))
        if not rid: continue
        try:
            out.append(parse_chart_xml(part.related_parts[rid].blob))
        except Exception as e:
            out.append({"type": "grafik", "title": "", "categories": [], "series": [], "error": repr(e)})
    return out

def _xlsx_ref_values(wb, ref: str) -> List[str]:
    if not ref: return []
    sheet, _, rng = ref.rpartition("!")
    sheet = sheet.strip("'").replace("''", "'")
    ws = wb[sheet] if sheet in wb.sheetnames else wb.active
    vals = []
    cells = ws[rng.replace("$", "")]
    if not isinstance(cells, tuple): cells = ((cells,),)
    for row in cells:
        for c in (row if isinstance(row, tuple) else (row,)): vals.append(_fmt_num(c.value))
    return vals

def parse_openpyxl_chart(ch, wb) -> dict:
    tag = getattr(ch, "tagname", "")
    ctype = (CHART_TYPES.get(tag) or CHART_TYPES.get(tag + "Chart")
             or {"col": "batang", "bar": "batang"}.get(getattr(ch, "type", ""), "grafik"))
    title = ""
    try:
        title = clean(" ".join(r.t or "" for p in ch.title.tx.rich.p for r in (p.r or [])))
    except Exception: pass
    cats, series = [], []
    for s in getattr(ch, "series", []):
        name = ""
        try: name = clean(s.tx.strRef.f and _xlsx_ref_values(wb, s.tx.strRef.f)[0])
        except Exception: pass
        try: vals = _xlsx_ref_values(wb, s.val.numRef.f)
        except Exception: vals = []
        try:
            c = _xlsx_ref_values(wb, (s.cat.numRef or s.cat.strRef).f)
            if len(c) > len(cats): cats = c
        except Exception: pass
        series.append({"name": name or f"Seri {len(series) + 1}", "values": vals})
    return {"type": ctype if isinstance(ctype, str) else "grafik", "title": title,
            "categories": cats, "series": series}

"""
## 10. Pipeline satu gambar → Block
`process_image()` adalah titik masuk untuk semua gambar (gambar di DOCX/XLSX, gambar tertanam di PDF, halaman scan). Urutannya: cek tanda tangan → **router grafik** (jika skor grafik tinggi: simpan aset + OCR label bila mutunya lolos) → deteksi tabel bergaris (area tabel di-*mask* lalu sisa teks di-OCR) → jika tidak ada grid, coba tabel tanpa garis → jika gagal, jadikan baris teks. Semua block diurutkan berdasarkan posisi vertikal sehingga urutan teks–tabel–teks terjaga; baris OCR nanti digabung jadi paragraf & diklasifikasi heading sama seperti teks native.
"""

def process_image(img: Image.Image, context: str = "", full_page=False, page=None) -> List[Block]:
    try:
        gray = prep(img)
    except Exception as e:
        return [Block("image", meta={"error": str(e), "asset": save_asset(img, page, "raw")})]
    H, W = gray.shape
    psm = 3 if full_page else 6            # 3 = layout otomatis (halaman), 6 = blok seragam (crop gambar)
    words_all = ocr_words(gray, psm=psm)
    det = {}
    if not full_page:
        sc = signature_score(gray, words_all, det)
        if sc >= 0.7:
            return [Block("signature", source="ocr", page=page,
                          meta={"score": sc, "method": "image_heuristic", "context": context, **det})]
    out = []   # (y, Block)
    smask = sat_mask(img, gray.shape)
    tables, vmask, lmask = find_grid_tables(gray, smask)

    # --- router: gambar grafik → jangan lewat jalur OCR tabel ---
    if not full_page:
        cs, cdet = chart_score(img, gray, bool(tables),
                               ocr_text=" ".join(w["text"] for w in words_all), mask=smask)
        if cs >= CFG["chart_score_min"]:
            q = ocr_quality(words_all)
            asset = save_asset(img, page, "chart")
            labels = lines_to_text(words_to_lines(words_all)) if q["ok"] else ""
            return [Block("chart", text=labels, source="ocr", page=page,
                          meta={"chart_source": "image", "chart_score": cs, "asset": asset,
                                "ocr": "ok" if q["ok"] else "failed", "quality": q, **cdet})]

    no_lines = gray.copy(); no_lines[lmask > 0] = 255          # hapus garis tabel sebelum OCR sel
    work = gray.copy(); cuts = []
    for t in tables:
        rows = grid_to_rows(no_lines, t, vmask)
        q = text_quality(" ".join(c for r in rows for c in r))
        if rows and q["ok"]:
            x0, y0, x1, y1 = t["bbox"]
            out.append((y0, Block("table", rows=rows, source="ocr", page=page,
                                  bbox=(x0 / W, y0 / H, x1 / W, y1 / H), meta={"method": "grid", "quality": q})))
            work[y0:y1, x0:x1] = 255; cuts.append(y0)
    words = ocr_words(work, psm=psm) if cuts else words_all
    q_text = ocr_quality(words)
    lines = words_to_lines(words)
    if not cuts and not full_page:
        bt = borderless_table(lines, W)
        if bt and q_text["ok"]:
            out.append((0, Block("table", rows=bt, source="ocr", page=page,
                                 meta={"method": "whitespace", "quality": q_text})))
            lines = []
    if lines and (q_text["ok"] or full_page):     # halaman scan: OCR satu-satunya sumber, tetap dipakai
        for l in lines:
            out.append((l["y0"], Block("paragraph", text=l["text"], source="ocr", page=page,
                                       bbox=(l["x0"] / W, l["y0"] / H, l["x1"] / W, l["y1"] / H),
                                       meta={"line": True, "h": l["y1"] - l["y0"], "H": H})))
    if full_page:
        sig = signature_near_nip(gray, words_all)
        if sig:
            nip_y = min(w["y0"] for w in words_all if w["text"].lower().startswith("nip"))
            out.append((nip_y - 1, Block("signature", source="ocr", page=page, meta=sig)))
        if not q_text["ok"]:                      # halaman scan yang OCR-nya buruk → simpan juga citranya
            out.append((10 ** 9, Block("image", source="ocr", page=page,
                                       meta={"asset": save_asset(img, page, "page"), "ocr": "low_quality",
                                             "quality": q_text})))
    if not out:                                   # tidak ada teks/tabel sama sekali
        sc = signature_score(gray, words_all, det)
        kind = "signature" if sc >= 0.5 else "image"      # sisanya diputuskan contextual_signatures()
        meta = {"score": sc, "context": context, **det}
        if kind == "image": meta["asset"] = save_asset(img, page, "img")
        out.append((0, Block(kind, source="ocr", page=page, meta=meta)))
    elif not full_page and not q_text["ok"] and not any(b.kind == "table" for _, b in out):
        out.append((10 ** 9, Block("image", source="ocr", page=page,
                                   meta={"asset": save_asset(img, page, "img"), "ocr": "failed", "quality": q_text})))
    return [b for _, b in sorted(out, key=lambda x: x[0])]

"""
## 11. Parser DOCX
Iterasi langsung pada elemen XML `w:body` agar **urutan paragraf & tabel terjaga** (API `doc.paragraphs`/`doc.tables` memisahkan keduanya). Menangani:
- style heading & penomoran otomatis (`w:numPr` tidak muncul di `.text`),
- teks di dalam *text box*,
- gambar inline/floating (`a:blip`) dan VML lama (`v:imagedata`) → `process_image`,
- tabel dengan merged cell (deduplikasi `_tc`), gambar di dalam sel diproses berurutan per paragraf (tanda tangan sering ditaruh di tabel → `[TANDA TANGAN]` di sel),
- kop surat di header section pertama.
"""

from docx.table import Table as DocxTable
from docx.text.paragraph import Paragraph as DocxParagraph

def _docx_images(el, part):
    """Return (list gambar PIL, list format yang gagal dibuka mis. emf/wmf)."""
    imgs, failed = [], []
    rids = [b.get(qn("r:embed")) for b in el.iter(qn("a:blip"))]
    rids += [v.get(qn("r:id")) for v in el.iter("{urn:schemas-microsoft-com:vml}imagedata")]
    for rid in filter(None, rids):
        try:
            rel = part.related_parts[rid]
            im = Image.open(io.BytesIO(rel.blob)); im.load()
            if min(im.size) >= CFG["min_image_px"]: imgs.append(im)
        except Exception:
            try: failed.append(Path(str(part.related_parts[rid].partname)).suffix.lower().lstrip("."))
            except Exception: failed.append("unknown")
    return imgs, failed

def _docx_para_text(p: DocxParagraph) -> str:
    t = p.text
    tb = " ".join(x.text or "" for x in p._p.iter(qn("w:t")) if any(a.tag == qn("w:txbxContent") for a in x.iterancestors()))
    if tb and tb not in t: t = (t + " " + tb).strip()
    if p._p.pPr is not None and p._p.pPr.numPr is not None and t.strip():
        lvl = p._p.pPr.numPr.ilvl
        indent = "  " * (int(lvl.val) if lvl is not None else 0)
        t = f"{indent}- {t.strip()}"
    return clean(t) if not t.lstrip().startswith("- ") else t.rstrip()

def _docx_table(tbl: DocxTable, part):
    rows, seen_ids, keep_alive, extra = [], set(), [], []
    for r in tbl.rows:
        row = []
        for c in r.cells:
            tc = c._tc
            if id(tc) in seen_ids: row.append(""); continue     # sel merge (horizontal/vertikal)
            seen_ids.add(id(tc)); keep_alive.append(tc)          # simpan referensi agar id() tidak dipakai ulang
            parts = []
            for ch in docx_charts(tc, part):                  # chart native di dalam sel
                blk = chart_to_block(ch, "docx_native"); extra.append(blk)
                parts.append(f"[GRAFIK: {blk.meta.get('title') or blk.meta['chart_type']}]")
            for p in c.paragraphs:                               # teks & gambar sesuai urutan paragraf
                if clean(p.text): parts.append(clean(p.text))
                ims, failed = _docx_images(p._p, part)
                for im in ims:
                    for b in process_image(im, context="table_cell"):
                        if b.kind == "signature": parts.append("[TANDA TANGAN]")
                        elif b.kind == "table": extra.append(b)
                        elif b.text: parts.append(b.text)
                        else: parts.append(f"[GAMBAR ink={b.meta.get('ink', '?')}]")   # jangan dibuang
                parts += [f"[GAMBAR format .{f} tidak terbaca]" for f in failed]
            for nt in c.tables:                                  # tabel bersarang → diratakan
                parts += [" | ".join(clean(cc.text) for cc in nr.cells) for nr in nt.rows]
            row.append(" ".join(parts))
        rows.append(row)
    flat = " ".join(c for r in rows for c in r).lower()
    if SIG_CONTEXT_RE.search(flat):        # blok tanda tangan → gambar polos dianggap tanda tangan
        rows = [[re.sub(r"\[GAMBAR ink=[^\]]*\]", "[TANDA TANGAN]", c) for c in r] for r in rows]
    return rows, extra

def parse_docx(path) -> ParsedDoc:
    d = docx.Document(path); part = d.part
    pd_ = ParsedDoc(str(path), "docx")
    try:   # kop surat
        for p in d.sections[0].header.paragraphs:
            if clean(p.text): pd_.blocks.append(Block("paragraph", text=clean(p.text), meta={"zone": "header"}))
    except Exception: pass
    for el in d.element.body.iterchildren():
        if el.tag == qn("w:p"):
            p = DocxParagraph(el, d)
            txt = _docx_para_text(p)
            if txt:
                lvl = heading_info(txt, p.style.name if p.style is not None else "")
                pd_.blocks.append(Block("heading", text=txt, level=lvl) if lvl else Block("paragraph", text=txt))
            for ch in docx_charts(el, part):
                pd_.blocks.append(chart_to_block(ch, "docx_native"))
            ims, failed = _docx_images(el, part)
            for im in ims:
                pd_.blocks.extend(process_image(im, context="body"))
            for f in failed:
                pd_.blocks.append(Block("image", meta={"unsupported_format": f}))
        elif el.tag == qn("w:tbl"):
            rows, extra = _docx_table(DocxTable(el, d), part)
            if rows: pd_.blocks.append(Block("table", rows=rows))
            pd_.blocks.extend(extra)
    return pd_

"""
## 12. Parser XLSX
Setiap sheet dibaca dengan `data_only=True` (nilai hasil formula). Merged cell dirapikan (nilai hanya di sel kiri-atas). Sheet dipecah menjadi **region** berdasarkan baris kosong; region yang hanya 1 kolom terisi → paragraf/heading, selebihnya → tabel. Gambar tertanam (`ws._images`) diproses dan disisipkan sesuai baris jangkarnya, sedangkan chart native (`ws._charts`) dibaca datanya langsung dari referensi selnya.
"""

def _fmt_cell(v):
    if v is None: return ""
    if isinstance(v, float) and v.is_integer(): v = int(v)
    if isinstance(v, (int, float)) and abs(v) >= 1000: return f"{v:,}".replace(",", ".")
    if isinstance(v, (datetime.date, datetime.datetime)): return v.strftime("%d-%m-%Y")
    return clean(v)

def parse_xlsx(path) -> ParsedDoc:
    wb = openpyxl.load_workbook(path, data_only=True)
    pd_ = ParsedDoc(str(path), "xlsx")
    for ws in wb.worksheets:
        if ws.sheet_state != "visible": continue
        grid = [[_fmt_cell(c.value) for c in row] for row in ws.iter_rows()]
        if not grid: continue
        ncol = max(len(r) for r in grid)
        keep_cols = [j for j in range(ncol) if any(j < len(r) and r[j] for r in grid)]
        grid = [[r[j] if j < len(r) else "" for j in keep_cols] for r in grid]
        images = {}
        for im in getattr(ws, "_images", []):
            try:
                r0 = im.anchor._from.row
                pil = Image.open(io.BytesIO(im._data())); pil.load()
                images.setdefault(r0, []).append(pil)
            except Exception: pass
        pd_.blocks.append(Block("heading", text=f"Sheet: {ws.title}", level=2, meta={"sheet": True}))
        for ch in getattr(ws, "_charts", []):
            try: pd_.blocks.append(chart_to_block(parse_openpyxl_chart(ch, wb), "xlsx_native"))
            except Exception as e: pd_.blocks.append(Block("chart", meta={"chart_source": "xlsx_native", "error": repr(e)}))
        region = []
        def flush():
            if not region: return
            widths = [sum(bool(c) for c in r) for r in region]
            if max(widths) <= 1:
                for r in region:
                    t = " ".join(c for c in r if c); lvl = heading_info(t)
                    pd_.blocks.append(Block("heading", text=t, level=lvl) if lvl else Block("paragraph", text=t))
            else:
                used = [j for j in range(len(region[0])) if any(r[j] for r in region)]
                pd_.blocks.append(Block("table", rows=[[r[j] for j in used] for r in region]))
            region.clear()
        for i, r in enumerate(grid):
            if any(r): region.append(r)
            else: flush()
            for pil in images.get(i, []):
                flush(); pd_.blocks.extend(process_image(pil, context=f"sheet:{ws.title}"))
        flush()
        for i in [k for k in images if k >= len(grid)]:
            for pil in images[i]: pd_.blocks.extend(process_image(pil, context=f"sheet:{ws.title}"))
    return pd_

"""
## 13. Parser PDF
Per halaman:
- **Halaman scan** (karakter native < `scanned_min_chars`) → render 300 DPI → `process_image(full_page=True)` (OCR teks, tabel grid, tanda tangan dekat NIP).
- **Halaman native** → `pdfplumber.find_tables()` untuk tabel bergaris (simpan bbox & posisi kolom untuk merge lintas halaman), `extract_text_lines()` untuk teks di luar tabel, gambar tertanam di-crop dari render halaman lalu → `process_image` (dilewati jika area gambar sudah punya text layer, misal PDF hasil OCR).
- Cek tanda tangan dekat "NIP" menggunakan render halaman + koordinat kata native (menangkap tanda tangan berupa gambar maupun vektor).
"""

def _inside(bb, box, margin=2):
    x0, t, x1, b = bb
    return x0 >= box[0] - margin and x1 <= box[2] + margin and t >= box[1] - margin and b <= box[3] + margin

def _render(doc_mu, pno, dpi) -> Image.Image:
    pix = doc_mu[pno].get_pixmap(dpi=dpi)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)

def parse_pdf(path) -> ParsedDoc:
    pd_ = ParsedDoc(str(path), "pdf")
    doc_mu = pymupdf.open(path)
    with pdfplumber.open(path) as pdf:
        pd_.meta["pages"] = len(pdf.pages)
        for pno, page in enumerate(pdf.pages):
            W, H = float(page.width), float(page.height)
            nb = lambda x0, t, x1, b: (x0 / W, t / H, x1 / W, b / H)
            n_chars = len([c for c in page.chars if c["text"].strip()])
            if n_chars < CFG["scanned_min_chars"]:
                for b in process_image(_render(doc_mu, pno, CFG["scan_dpi"]), full_page=True, page=pno + 1):
                    b.page = pno + 1; pd_.blocks.append(b)
                pd_.meta.setdefault("scanned_pages", []).append(pno + 1)
                continue
            items = []   # (top, Block)
            tables = page.find_tables({"vertical_strategy": "lines", "horizontal_strategy": "lines"})
            tboxes = []
            for t in tables:
                rows = [[clean(c).replace("\n", " ") if c else "" for c in r] for r in t.extract()]
                rows = [r for r in rows if any(r)]
                if not rows or max(len(r) for r in rows) < 2: continue
                tboxes.append(t.bbox)
                col_x = []
                try:
                    first = max(t.rows, key=lambda r: sum(c is not None for c in r.cells))
                    col_x = [round(c[0] / W, 3) for c in first.cells if c is not None]
                except Exception: pass
                items.append((t.bbox[1], Block("table", rows=rows, page=pno + 1, bbox=nb(*t.bbox), meta={"col_x": col_x})))
            for ln in page.extract_text_lines(layout=False, strip=True):
                bb = (ln["x0"], ln["top"], ln["x1"], ln["bottom"])
                if any(_inside(bb, tb) for tb in tboxes) or not clean(ln["text"]): continue
                items.append((ln["top"], Block("paragraph", text=clean(ln["text"]), page=pno + 1, bbox=nb(*bb),
                                               meta={"line": True, "h": ln["bottom"] - ln["top"], "H": H})))
            rendered = None
            for im in page.images:
                bb = (im["x0"], im["top"], im["x1"], im["bottom"])
                if (bb[2] - bb[0]) < 20 or (bb[3] - bb[1]) < 15: continue
                chars_in = sum(1 for c in page.chars if _inside((c["x0"], c["top"], c["x1"], c["bottom"]), bb))
                if chars_in > 50: continue                # sudah punya text layer
                rendered = rendered or _render(doc_mu, pno, CFG["render_dpi"])
                s = rendered.width / W
                crop = rendered.crop((max(0, int(bb[0] * s)), max(0, int(bb[1] * s)),
                                      min(rendered.width, int(bb[2] * s)), min(rendered.height, int(bb[3] * s))))
                for b in process_image(crop, context=f"pdf_page_{pno + 1}", page=pno + 1):
                    b.page = pno + 1; b.bbox = nb(*bb); items.append((bb[1], b))
            words = page.extract_words()
            if any(re.fullmatch(r"nip\.?:?", w["text"].lower()) for w in words) and not any(b.kind == "signature" for _, b in items):
                rendered = rendered or _render(doc_mu, pno, CFG["render_dpi"])
                s = rendered.width / W
                pw = [{"text": w["text"], "x0": int(w["x0"] * s), "y0": int(w["top"] * s), "x1": int(w["x1"] * s),
                       "y1": int(w["bottom"] * s), "conf": 99} for w in words]
                sig = signature_near_nip(pil_to_gray(rendered), pw)
                if sig:
                    nip_top = min(w["top"] for w in words if w["text"].lower().startswith("nip"))
                    items.append((nip_top - 0.5, Block("signature", page=pno + 1, meta=sig)))
            pd_.blocks.extend(b for _, b in sorted(items, key=lambda x: x[0]))
    doc_mu.close()
    return pd_

"""
## 14. Penggabungan tabel yang terpisah antar halaman
Dua tabel digabung bila: tabel A adalah konten terakhir di halaman *n* dan menyentuh bagian bawah, tabel B adalah konten pertama di halaman *n+1* dan dimulai di bagian atas (header/footer & nomor halaman diabaikan), **jumlah kolom sama** dan **posisi kolom mirip** (jika tersedia). Perlakuan khusus:
- **header berulang** di halaman berikutnya dibuang,
- **baris yang terpotong** (kolom pertama/nomor kosong di baris awal B) disambung ke baris terakhir A.
Untuk DOCX (tanpa halaman), dua tabel berurutan tanpa teks di antaranya digabung hanya jika header-nya identik.
"""

SIG_CONTEXT_RE = re.compile(r"penanggung\s*jawab|\bnip\b|pejabat\s+pembuat|kuasa\s+pengguna|\bkpa\b|\bppk\b|mengetahui|menyetujui|kepala\s+(bagian|biro|pusat|dinas)|direktur", re.I)
PAGE_NUM_RE = re.compile(r"^\s*(hal(aman)?\.?\s*)?-?\s*\d+\s*-?(\s*(dari|/|of)\s*\d+)?\s*$", re.I)

def _is_margin(b: Block) -> bool:
    if b.kind != "paragraph" or b.bbox is None: return False
    return (b.bbox[1] < 0.07 or b.bbox[3] > 0.94) and len(b.text) < 100

def _norm_row(r): return [re.sub(r"\W+", "", c.lower()) for c in r]

def _cols_compatible(a: Block, b: Block) -> bool:
    na, nb_ = max(map(len, a.rows)), max(map(len, b.rows))
    if na != nb_: return False
    xa, xb = a.meta.get("col_x"), b.meta.get("col_x")
    if xa and xb and len(xa) == len(xb):
        return all(abs(p - q) <= CFG["xpage_col_tol"] for p, q in zip(xa, xb))
    return True

def _append_table(a: Block, b: Block):
    rows = b.rows
    if rows and _norm_row(rows[0]) == _norm_row(a.rows[0]): rows = rows[1:]       # header berulang
    if rows and a.rows and not rows[0][0].strip() and sum(bool(c) for c in rows[0]) >= 1 \
            and not re.match(r"^\d+$", rows[0][0]):
        a.rows[-1] = [(x + " " + y).strip() for x, y in zip(a.rows[-1], rows[0])]     # baris terpotong
        rows = rows[1:]
    a.rows.extend(rows)
    a.meta["pages"] = sorted(set(a.meta.get("pages", [a.page]) + b.meta.get("pages", [b.page])) - {None})
    if b.source == "ocr": a.source = "ocr" if a.source == "ocr" else "mixed"

def merge_cross_page_tables(blocks: List[Block], paged=True) -> List[Block]:
    out = []
    for b in blocks:
        if b.kind != "table" or not out:
            out.append(b); continue
        prev_i = len(out) - 1
        while prev_i >= 0 and paged and _is_margin(out[prev_i]): prev_i -= 1
        prev = out[prev_i] if prev_i >= 0 else None
        if prev is None or prev.kind != "table" or not _cols_compatible(prev, b):
            out.append(b); continue
        if paged and prev.page and b.page:
            last_page = max(prev.meta.get("pages", [prev.page]))
            first_on_page = all(_is_margin(x) for x in out[prev_i + 1:])
            ok = (b.page == last_page + 1 and first_on_page
                  and (prev.bbox is None or prev.bbox[3] > CFG["xpage_bottom"])
                  and (b.bbox is None or b.bbox[1] < CFG["xpage_top"]))
        else:
            ok = prev_i == len(out) - 1 and _norm_row(prev.rows[0]) == _norm_row(b.rows[0])
        if ok:
            _append_table(prev, b)
            del out[prev_i + 1:]          # buang header/footer halaman di antara potongan tabel
        else:
            out.append(b)
    return out

"""
## 15. Post-processing
- Buang nomor halaman.
- Gabungkan baris teks PDF/OCR menjadi paragraf (jarak baris kecil, baris sebelumnya hampir penuh, bukan awal nomor/bullet/`Label :`/NIP).
- Klasifikasi heading untuk paragraf dari PDF/OCR.
- Grafik tanpa judul mewarisi kalimat pengantar di atasnya sebagai caption.
- Tanda tangan kontekstual: block `image` tanpa teks di antara "Penanggung Jawab" dan "NIP" → `signature`.
"""

LIST_START = re.compile(r"^\s*([-•●▪*]|\d{1,2}[\.\)]|[a-zA-Z][\.\)]|[IVX]{1,4}\.)\s+")
KV_START = re.compile(r"^[A-Za-z][^:]{1,60}:\s")

def merge_pdf_lines(blocks: List[Block]) -> List[Block]:
    out = []
    for b in blocks:
        prev = out[-1] if out else None
        if (b.kind == "paragraph" and b.meta.get("line") and prev is not None and prev.kind == "paragraph"
                and prev.meta.get("line") and prev.page == b.page and prev.bbox and b.bbox
                and not LIST_START.match(b.text) and not KV_START.match(b.text)
                and not heading_info(prev.text) and not heading_info(b.text)
                and (prev.bbox[2] - prev.bbox[0]) > 0.55 and not re.match(r"(?i)nip\b", b.text)
                and (b.bbox[1] - prev.bbox[3]) * b.meta.get("H", 842) < 0.8 * prev.meta.get("h", 12)):
            prev.text = prev.text + " " + b.text
            prev.bbox = (min(prev.bbox[0], b.bbox[0]), prev.bbox[1], max(prev.bbox[2], b.bbox[2]), b.bbox[3])
        else:
            out.append(b)
    return out

def classify_headings(blocks):
    for b in blocks:
        if b.kind == "paragraph" and not b.meta.get("zone"):
            lvl = heading_info(b.text)
            if lvl: b.kind, b.level = "heading", lvl
    return blocks

def block_text(b: Block) -> str:
    if b.kind in ("table", "chart"): return " ".join(c for r in b.rows for c in r) + " " + (b.meta.get("title") or "")
    return b.text

def contextual_signatures(blocks):
    for i, b in enumerate(blocks):
        if b.kind != "image": continue
        around = " ".join(block_text(x) for x in blocks[max(0, i - 4):i + 4] if x is not b).lower()
        if SIG_CONTEXT_RE.search(around):
            b.kind = "signature"; b.meta["method"] = "context"
    return blocks

def chart_captions(blocks):
    """Grafik tanpa judul → pakai kalimat pengantar di atasnya sebagai caption."""
    for i, b in enumerate(blocks):
        if b.kind != "chart" or b.meta.get("title"): continue
        near = list(reversed(blocks[max(0, i - 2):i])) + blocks[i + 1:i + 3]   # caption bisa di atas / di bawah
        for other in near:
            t = clean(other.text)
            if other.kind in ("paragraph", "heading") and t and len(t) < 120 \
                    and re.search(r"grafik|gambar|diagram|chart|bagan|gantt", t, re.I):
                b.meta["title"] = t.rstrip(" :"); b.meta["title_source"] = "caption"; break
    return blocks

def postprocess(pd_: ParsedDoc) -> ParsedDoc:
    bl = [b for b in pd_.blocks if not (b.kind == "paragraph" and PAGE_NUM_RE.match(b.text or ""))]
    bl = merge_pdf_lines(bl)
    bl = classify_headings(bl)
    bl = contextual_signatures(bl)
    bl = chart_captions(bl)
    bl = merge_cross_page_tables(bl, paged=(pd_.doc_type == "pdf"))
    pd_.blocks = bl
    return pd_

"""
## 16. Markdown converter
Mengubah `ParsedDoc` menjadi markdown yang rapi & konsisten untuk model:
- **front-matter YAML**: sumber, tipe, jumlah halaman, statistik (tabel, blok OCR, tanda tangan terdeteksi, halaman scan),
- heading + anotasi `<!-- section: ... -->` (nama kanonik checklist),
- pasangan `Label : Nilai` → `**Label**: Nilai`,
- blok `chart`: komentar metadata + judul + tabel data (chart native) atau referensi aset gambar (chart raster),
- blok `image` yang OCR-nya ditolak: `![...](assets/...)` + caption teks agar model tahu ada informasi di posisi itu,
- tabel layout 1 baris (mis. blok tanda tangan) → paragraf biasa,
- tabel GFM (escape `|`, baris dinormalkan, header generik bila baris pertama kosong) + anotasi halaman & sumber,
- penanda `<!-- source: ocr -->` untuk teks hasil OCR, tanda tangan (`**[TANDA TANGAN TERDETEKSI]**`), gambar tanpa teks, penanda `<!-- page n -->`.
"""

def _esc(c: str) -> str:
    return clean(c).replace("|", "\\|").replace("\n", "<br>")

def table_to_md(rows: List[List[str]]) -> str:
    n = max(len(r) for r in rows)
    rows = [r + [""] * (n - len(r)) for r in rows]
    header = rows[0] if any(rows[0]) else [f"Kolom {i + 1}" for i in range(n)]
    body = rows[1:] if any(rows[0]) else rows
    header = [_esc(h) or f"Kolom {i + 1}" for i, h in enumerate(header)]
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] * n) + "|"]
    lines += ["| " + " | ".join(_esc(c) for c in r) + " |" for r in body]
    return "\n".join(lines)

def kv_format(text: str) -> str:
    m = re.match(r"^(?P<k>[A-Za-z][A-Za-z0-9 /\.\-\(\)&]{1,60}?)\s*:\s*(?P<v>.*)$", text)
    if m and not text.lstrip().startswith("- "):
        return f"**{m.group('k').strip()}**: {m.group('v').strip()}"
    return text

def to_markdown(pd_: ParsedDoc) -> str:
    bl = pd_.blocks
    stats = {
        "tables": sum(b.kind == "table" for b in bl),
        "ocr_blocks": sum(b.source in ("ocr", "mixed") for b in bl),
        "signature_detected": any(b.kind == "signature" for b in bl)
                              or any("[TANDA TANGAN]" in c for b in bl if b.kind == "table" for r in b.rows for c in r),
        "merged_cross_page_tables": sum(len(b.meta.get("pages", [])) > 1 for b in bl if b.kind == "table"),
        "charts_native": sum(b.kind == "chart" and b.meta.get("chart_source", "").endswith("native") for b in bl),
        "charts_as_image": sum(b.kind == "chart" and b.meta.get("chart_source") == "image" for b in bl),
        "ocr_rejected": sum(b.kind == "image" and b.meta.get("ocr") in ("failed", "low_quality") for b in bl),
        "assets": sorted({b.meta["asset"] for b in bl if b.meta.get("asset")}),
    }
    fm = {"source_file": Path(pd_.path).name, "doc_type": pd_.doc_type, "pages": pd_.meta.get("pages"),
          "scanned_pages": pd_.meta.get("scanned_pages", []), "extracted_at": datetime.datetime.now().isoformat(timespec="seconds"),
          **stats}
    out = ["---"] + [f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in fm.items()] + ["---", ""]
    cur_page, prev_src = None, None
    for b in bl:
        if b.page and b.page != cur_page:
            cur_page = b.page; out.append(f"<!-- page {cur_page} -->\n")
        if b.source == "ocr" and prev_src != "ocr" and b.kind in ("heading", "paragraph"):
            out.append("<!-- source: ocr -->")
        if b.kind == "heading":
            out.append("#" * max(1, min(b.level or 2, 6)) + " " + b.text.lstrip("- ").strip())
            sec = match_section(b.text)
            if sec: out.append(f"<!-- section: {sec} -->")
        elif b.kind == "paragraph":
            out.append("\n".join(kv_format(x) for x in b.text.split("\n")))
        elif b.kind == "chart":
            note = (f"<!-- chart: source={b.meta.get('chart_source')}, type={b.meta.get('chart_type', 'grafik')}"
                    + (f", title=\"{b.meta['title']}\"" if b.meta.get("title") else "")
                    + (f", ocr={b.meta['ocr']}" if b.meta.get("ocr") else "")
                    + (f", asset={b.meta['asset']}" if b.meta.get("asset") else "") + " -->")
            out.append(note)
            label = b.meta.get("title") or "Grafik"
            out.append(f"**Grafik: {label}** ({b.meta.get('chart_type', 'grafik')})")
            if b.meta.get("asset"):
                out.append(f"![{label}]({b.meta['asset']})")
            if b.rows:
                out.append(table_to_md(b.rows))
            elif b.text:
                out += ["<!-- label hasil OCR pada grafik (bukan data asli) -->", b.text]
            else:
                out.append("*[GRAFIK — data tidak dapat diekstraksi sebagai teks; lihat berkas gambar]*")
        elif b.kind == "table" and (len(b.rows) == 1 or sum(bool(c) for r in b.rows for c in r) <= 2):
            out.append("\n\n".join(clean(c) for r in b.rows for c in r if clean(c)))   # tabel layout (mis. blok tanda tangan)
        elif b.kind == "table":
            pages = b.meta.get("pages") or ([b.page] if b.page else [])
            note = f"<!-- table: source={b.source}" + (f", pages={'-'.join(map(str, [pages[0], pages[-1]]))}" if pages else "")
            note += (f", method={b.meta['method']}" if b.meta.get("method") else "") + " -->"
            out += [note, table_to_md(b.rows)]
        elif b.kind == "signature":
            info = ", ".join(f"{k}={v}" for k, v in b.meta.items() if k in ("method", "score", "ink_ratio"))
            out.append(f"**[TANDA TANGAN TERDETEKSI]** <!-- {info} -->")
        elif b.kind == "image":
            if b.meta.get("asset"):
                out.append(f"<!-- image: asset={b.meta['asset']}, ocr={b.meta.get('ocr', 'none')} -->")
                out.append(f"![Gambar halaman {b.page or ''}]({b.meta['asset']})".replace(" )", ")"))
                out.append("*[GAMBAR — teks tidak dapat diekstraksi; lihat berkas gambar]*")
            else:
                out.append("*[GAMBAR tanpa teks terbaca]*")
        out.append(""); prev_src = b.source
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"

"""
## 17. Fungsi utama & batch
`extract_to_markdown()` membuat `AssetManager` khusus dokumen tersebut, memilih parser berdasarkan ekstensi (`.docx`, `.xlsx/.xlsm`, `.pdf`, gambar), menjalankan post-processing, lalu menulis `.md` ke folder output. `batch_extract()` memproses satu folder sekaligus dan melaporkan error per file tanpa menghentikan proses.
"""

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}

def parse_any(path) -> ParsedDoc:
    ext = Path(path).suffix.lower()
    if ext == ".docx": return parse_docx(path)
    if ext in (".xlsx", ".xlsm"): return parse_xlsx(path)
    if ext == ".pdf": return parse_pdf(path)
    if ext in IMAGE_EXT:
        pd_ = ParsedDoc(str(path), "image", meta={"pages": 1})
        pd_.blocks = process_image(Image.open(path), full_page=True, page=1)
        return pd_
    raise ValueError(f"Format tidak didukung: {ext}")

def extract_to_markdown(path, out_dir="output_md") -> Path:
    global _ASSETS
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    _ASSETS = AssetManager(Path(path).stem, out_dir)     # aset per dokumen, path relatif dari file .md
    try:
        pd_ = postprocess(parse_any(path))
        md_text = to_markdown(pd_)
    finally:
        _ASSETS = None
    out_path = out / f"{Path(path).stem}_{Path(path).suffix.lstrip('.').lower()}.md"   # hindari tabrakan nama
    out_path.write_text(md_text, encoding="utf-8")
    return out_path

def batch_extract(in_dir, out_dir="output_md"):
    report = []
    for p in sorted(Path(in_dir).iterdir()):
        if p.suffix.lower() not in {".docx", ".xlsx", ".xlsm", ".pdf"} | IMAGE_EXT: continue
        try:
            report.append({"file": p.name, "ok": True, "md": str(extract_to_markdown(p, out_dir))})
        except Exception as e:
            report.append({"file": p.name, "ok": False, "error": repr(e)})
    return report

"""
## 18. (Opsional) Buat dokumen uji sintetis
Membuat 3 file uji yang mereproduksi karakteristik TOR bermasalah:
- `sample_tor.docx` — tabel identitas, section bernomor, tabel RAB, **chart native Word**, **grafik berupa gambar**, **Gantt chart berupa gambar**, dan tanda tangan di dalam sel tabel.
- `sample_tor.xlsx` — data + **chart native Excel**.
- `sample_tor.pdf` — tabel RAB **terpotong antar halaman** dengan header berulang + gambar tabel **tanpa garis & jarak kolom tidak seragam** + tanda tangan berupa gambar.
- `sample_tor_scan.pdf` — halaman **hasil scan** (semua jadi gambar) berisi tabel bergaris.
Lewati cell ini jika sudah punya dokumen asli.
"""

"""
## 18b. Debug tanda tangan pada DOCX
Menampilkan setiap gambar yang tertanam di DOCX beserta ukuran, rasio tinta, jumlah kata terbaca, jumlah goresan, dan skor tanda tangan. Pakai cell ini untuk mengkalibrasi `sig_ink_min` / `sig_ink_max` / ambang skor jika tanda tangan pada TOR asli tidak terdeteksi, atau untuk melihat gambar yang formatnya tidak terbaca (EMF/WMF).
"""

"""
## 19. Jalankan ekstraksi
Memproses semua dokumen di folder input dan menampilkan laporan per file. Ganti `sample_docs` dengan folder TOR asli.
"""

"""
## 20. Pratinjau hasil
Menampilkan isi `.md` untuk pengecekan manual (tabel lintas halaman sudah tergabung, tanda tangan terdeteksi, section teranotasi).
"""


# =============================================================================
# CLI — dipakai: python tor_extractor.py <folder_input> <folder_output_md>
# =============================================================================
if __name__ == "__main__":
    import sys
    if len(sys.argv) != 3:
        print("pakai: python tor_extractor.py <folder_input> <folder_output_md>"); sys.exit(2)
    rep = batch_extract(sys.argv[1], sys.argv[2])
    for r in rep:
        print(("OK   " if r["ok"] else "GAGAL ") + r["file"] + ("" if r["ok"] else f" -> {r['error']!r}"))
    sys.exit(0 if all(r["ok"] for r in rep) and rep else 1)
