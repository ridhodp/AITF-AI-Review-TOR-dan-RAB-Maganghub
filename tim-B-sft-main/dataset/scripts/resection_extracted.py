"""Pecah ulang bab TOR asli yang ekstraksinya tidak terbagi (2026-11-21).

Sasaran: TOR dengan <= 3 bagian atau bagian > 6.000 token (perkiraan karakter/4). Bagian dipecah pada baris judul
"A. ..."/"1. ..."/"IV. ..." yang memuat kosakata bab TOR (latar belakang, dasar hukum, penerima manfaat, metode, risiko, ...).
Baris daftar biasa (mis. "2. Nilai Opini Laporan Keuangan") dan butir yang diakhiri koma/titik koma tidak dianggap judul.
Masukan dataset/extracted/ (tidak diubah) -> keluaran dataset/extracted_v2/ (semua TOR; yang dipecah diberi `resection`).
"""
import glob, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
SRC, DST = os.path.join(HERE, "..", "extracted"), os.path.join(HERE, "..", "extracted_v2")
KATA = (r"latar belakang|dasar hukum|landasan|gambaran umum|obyektif|objektif|tujuan|ruang lingkup|coverage|penerima manfaat|"
        r"manfaat program|strategi pencapaian|metode pelaksanaan|metode|tahapan|kurun waktu|timeline|workplan|jadwal|"
        r"biaya|cost benefit|analisis biaya|analisa biaya|manajemen risiko|risiko|key performance|\bkpi\b|"
        r"indikator kinerja utama|penanggung jawab|rincian output|pohon kinerja|catatan pagu")
JUDUL = re.compile(r"^\s*(?:[A-Z]|[IVX]{1,4}|\d{1,2})\.\s+(.{3,80}?)\s*$")
tok = lambda s: len(s) // 4


def judul(line):
    m = JUDUL.match(line)
    indikator = re.match(r"(?:nilai|persentase|jumlah|indeks|tingkat|rasio|monitoring)\b", m.group(1), re.I) if m else None
    return bool(m and re.search(KATA, m.group(1), re.I) and not indikator and not re.search(r"[,;]$", line.strip()))


def pecah(sec):
    """Satu bagian -> beberapa bagian pada baris judul. Bagian awal sebelum judul pertama tetap memakai nama lama."""
    out, cur, nama = [], [], sec["bagian"]
    for line in sec["teks"].split("\n"):
        if judul(line) and cur and "\n".join(cur).strip():
            out.append({**sec, "bagian": nama, "teks": "\n".join(cur).strip()})
            cur, nama = [line], line.strip()
        else:
            if judul(line) and not "\n".join(cur).strip():
                nama = line.strip()
            cur.append(line)
    if "\n".join(cur).strip():
        out.append({**sec, "bagian": nama, "teks": "\n".join(cur).strip()})
    return out


def main():
    os.makedirs(DST, exist_ok=True)
    laporan = []
    for p in sorted(glob.glob(os.path.join(SRC, "*.json"))):
        d = json.load(open(p, encoding="utf-8"))
        sasaran = len(d["sections"]) <= 3 or any(tok(s["teks"]) > 6000 for s in d["sections"])
        if sasaran:
            baru = []
            for s in d["sections"]:
                baru += pecah(s) if (len(d["sections"]) <= 3 or tok(s["teks"]) > 6000) else [s]
            if len(baru) > len(d["sections"]):
                laporan.append((d["document_id"], len(d["sections"]), len(baru), max(tok(s["teks"]) for s in d["sections"]), max(tok(s["teks"]) for s in baru)))
                d = {**d, "sections": baru, "resection": {"tanggal": "2026-11-21", "bagian_lama": len(d["sections"])}}
        json.dump(d, open(os.path.join(DST, os.path.basename(p)), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"TOR dipecah ulang: {len(laporan)}")
    for x in laporan:
        print(f"  {x[0][:34]:34} bagian {x[1]:2} -> {x[2]:2} | bagian terbesar {x[3]:5} -> {x[4]:5} token")


if __name__ == "__main__":
    main()
