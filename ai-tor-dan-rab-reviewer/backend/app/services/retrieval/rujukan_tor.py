"""Deteksi rujukan di narasi TOR: rujukan peraturan dan rujukan kebijakan (butir II.A.1).

Rujukan peraturan dinormalkan ke kunci bersama sisi TOR dan sisi koleksi acuan:
    regulasi_id = jenis:nomor:tahun      mis. "perpres:174:2024", "pmk:32:2025", "uud:0:1945"
    pasal, ayat, huruf                   mis. 64, 2, None

Rujukan dikenali dari bentuk baku penulisan peraturan (UU 12/2011):
    [Pasal N [ayat (n)] [huruf x]]  JENIS  [(singkatan)]  Nomor N Tahun T   |   JENIS N/T   |   Nomor N/PMK.xx/T
JENIS adalah daftar tertutup (JENIS_ALIAS); "Lembaran Negara ... Nomor", "Berita Negara ... Nomor" dsb. tidak cocok.

Rujukan kebijakan (``rujukan_kebijakan``): PN / Asta Cita bernomor, direktif (Perpres/Inpres/Keppres/Kepmen), dan
PKPN / program prioritas tanpa nomor. Pencarian acuannya ada di rujukan_acuan.py.
"""
import re

# Jenis peraturan: frasa di teks -> kode. Urutan penting (yang lebih panjang dulu) ditangani saat membangun regex.
KEMENTERIAN = {  # nama kementerian setelah "Peraturan/Keputusan Menteri" -> akhiran kode
    "keuangan": "k", "komunikasi dan digital": "komdigi", "komunikasi dan informatika": "kominfo",
    "dalam negeri": "dagri", "pendayagunaan aparatur negara dan reformasi birokrasi": "panrb",
    "perencanaan pembangunan nasional": "ppn", "sekretaris negara": "setneg",
}
JENIS_ALIAS = {
    "undang-undang dasar": "uud", "uud": "uud",
    "peraturan pemerintah pengganti undang-undang": "perpu", "perpu": "perpu", "perppu": "perpu",
    "undang-undang": "uu", "uu": "uu",
    "peraturan pemerintah": "pp", "pp": "pp",
    "peraturan presiden": "perpres", "perpres": "perpres",
    "keputusan presiden": "keppres", "keppres": "keppres",
    "instruksi presiden": "inpres", "inpres": "inpres",
    "pmk": "pmk", "kmk": "kmk", "pmppn": "permenppn",
    "permenkomdigi": "permenkomdigi", "permenkominfo": "permenkominfo", "permendagri": "permendagri",
    "permenpanrb": "permenpanrb", "permenpan-rb": "permenpanrb", "permenppn": "permenppn",
    "kepmenkomdigi": "kepmenkomdigi", "kepmenkominfo": "kepmenkominfo",
    "peraturan daerah": "perda", "perda": "perda",
    "peraturan badan": "perban", "peraturan lembaga": "perlem",
}
for _nama, _kode in KEMENTERIAN.items():
    JENIS_ALIAS[f"peraturan menteri {_nama}"] = "pmk" if _kode == "k" else f"permen{_kode}"
    JENIS_ALIAS[f"keputusan menteri {_nama}"] = "kmk" if _kode == "k" else f"kepmen{_kode}"
JENIS_ALIAS["peraturan menteri"] = "permen"      # kementerian tak dikenal
JENIS_ALIAS["keputusan menteri"] = "kepmen"

_jenis_rx = "|".join(re.escape(k).replace(r"\ ", r"\s+").replace(r"\-", r"[\s-]?")
                     for k in sorted(JENIS_ALIAS, key=len, reverse=True))
_PASAL = r"Pasal\s+(?P<{p}>\d+)\s*(?P<{p}h>[A-Z])?\b(?:\s+ayat\s+\((?P<{p}a>\d+)\))?(?:\s+huruf\s+(?P<{p}u>[a-z])\b)?"
RUJUKAN = re.compile(
    r"(?:" + _PASAL.format(p="pd") + r"\s+)?"                                   # pasal di depan (bentuk umum)
    r"(?<!\w)(?P<jenis>" + _jenis_rx + r")"                                     # bukan di tengah kata (…pp 5/2024)
    r"(?:\s+(?:Negara\s+)?Republik\s+Indonesia)?(?:\s+\([A-Za-z-]+\))?"         # "... Republik Indonesia", "(Inpres)"
    r"(?:"
    r"\s+(?:Nomor|No\.?)\s*(?P<n1>\d+)\s*(?:/\s*PMK\.\d+\s*/\s*|\s+Tahun\s+|/\s*)(?P<t1>\d{4})"   # Nomor N Tahun T | N/PMK.xx/T | N/T
    r"|\s+(?P<n2>\d+)\s*/\s*(?P<t2>\d{4})"                                      # UU 14/2008
    r"|\s+(?:Tahun\s+)?(?P<t3>19\d\d)(?=\D)"                                    # UUD (Tahun) 1945 -- hanya untuk uud
    r")"
    r"(?:\s+" + _PASAL.format(p="pb") + r")?",                                  # pasal di belakang ("UUD 1945 Pasal 28 F")
    re.I)


def _kode_jenis(teks):
    k = re.sub(r"\s+", " ", teks.lower())
    k = re.sub(r"undang[\s-]?undang", "undang-undang", k)
    return JENIS_ALIAS.get(k) or JENIS_ALIAS.get(k.replace(" ", ""))


def cari_rujukan(teks):
    """Teks bebas -> list dict {regulasi_id, jenis, nomor, tahun, pasal, ayat, huruf, teks, span}."""
    out = []
    for m in RUJUKAN.finditer(teks):
        jenis = _kode_jenis(m["jenis"])
        if jenis is None:
            continue
        if m["t3"]:                                   # bentuk tanpa nomor hanya sah untuk UUD
            if jenis != "uud":
                continue
            nomor, tahun = 0, m["t3"]
        else:
            nomor, tahun = int(m["n1"] or m["n2"]), m["t1"] or m["t2"]
        p = "pd" if m["pd"] else ("pb" if m["pb"] else None)
        # pasal berderet di depan: "Pasal 28 dan Pasal 81 <peraturan>" / "Pasal 5, Pasal 6, dan Pasal 7 <peraturan>"
        kiri = teks[:m.start()]
        while p == "pd":
            d = re.search(r"Pasal\s+(\d+)\s*([A-Z])?\b(?:\s+ayat\s+\((\d+)\))?\s*(?:,\s*dan|,|dan|serta)\s*$", kiri)
            if not d:
                break
            out.append({"regulasi_id": f"{jenis}:{nomor}:{tahun}", "jenis": jenis, "nomor": nomor, "tahun": int(tahun),
                        "pasal": d[1] + (d[2] or "").upper(), "ayat": int(d[3]) if d[3] else None, "huruf": None,
                        "teks": re.sub(r"\s+", " ", d.group(0) + " " + m.group(0)).strip(), "span": (d.start(), m.end())})
            kiri = kiri[:d.start()]
        out.append({"regulasi_id": f"{jenis}:{nomor}:{tahun}", "jenis": jenis, "nomor": nomor, "tahun": int(tahun),
                    "pasal": (m[p] + (m[p + "h"] or "").upper()) if p else None,
                    "ayat": int(m[p + "a"]) if p and m[p + "a"] else None,
                    "huruf": m[p + "u"] if p and m[p + "u"] else None,
                    "teks": re.sub(r"\s+", " ", m.group(0)).strip(), "span": m.span()})
    return out


# Rujukan KEBIJAKAN (butir II.A.1): PN / Asta Cita (bernomor) dan PKPN / program prioritas / direktif (tanpa nomor).
# Asta Cita N = Prioritas Nasional N (RPJMN 2025-2029 menurunkan 8 PN dari 8 Asta Cita); nama PN diambil dari koleksi.
_NOMOR = r"(?:ke[-\s]?|nomor\s*|no\.?\s*|poin\s*|butir\s*|\(\s*)?([1-8])\b"
POLA_PN = [("asta_cita", re.compile(r"Asta\s*Cita\s*" + _NOMOR, re.I)),
           ("pn", re.compile(r"Prioritas\s+Nasional\s*" + _NOMOR, re.I)),
           ("pn", re.compile(r"\bPN\s*[-.]?\s*([1-8])\b"))]
POLA_TANPA_NOMOR = re.compile(
    r"\bPKPN\b|Program\s+Kerja\s+Prioritas\s+Nasional|\bklaster\b|Program\s+Hasil\s+Terbaik\s+Cepat|\bPHTC\b|"
    r"Prioritas\s+Presiden|Direktif\s+(?:Presiden|Menteri)|Arahan\s+(?:Presiden|Menteri)|Program\s+Prioritas", re.I)
JENIS_DIREKTIF = ("perpres", "inpres", "keppres", "kepmen")   # peraturan yang dihitung "direktif" untuk II.A.1


def kalimat_dari(teks):
    """Teks section -> kalimat (dipisah '.', ';', baris baru, butir list); spasi dirapikan."""
    teks = re.sub(r"[ \t]+", " ", teks)
    out = []
    # titik singkatan (No., Nmr., Thn., Kep., Ps.) bukan akhir kalimat
    for k in re.split(r"(?<!\bNo\.)(?<!\bno\.)(?<!\bNmr\.)(?<!\bThn\.)(?<!\bKep\.)(?<!\bPs\.)(?<=[.;])\s+|\n+", teks):
        k = k.strip(" -*#\t")
        if len(k) > 15:
            out.append(k)
    return out


def rujukan_kebijakan(sections):
    """sections: [(judul_section, teks)] -> rujukan kebijakan unik:
    {jenis: pn|asta_cita|tanpa_nomor|direktif, nomor (PN), regulasi_id (direktif), kutipan, section}.
    Rujukan peraturan di section Dasar Hukum diabaikan (daftar dasar hukum bukan pernyataan keterkaitan)."""
    out, seen = [], set()
    bagian = []                                    # pecah per subjudul markdown di dalam section ("## a. Dasar Hukum")
    for judul, teks in sections:
        sub, buf = judul, []
        for ln in teks.split("\n"):
            m = re.match(r"^\s*#+\s*(?:[a-z0-9]{1,3}[.)]\s*)?(.+?)\s*$", ln, re.I)
            if m:
                bagian.append((sub, "\n".join(buf)))
                sub, buf = m[1], []
            else:
                buf.append(ln)
        bagian.append((sub, "\n".join(buf)))
    for judul, teks in bagian:
        dasar = bool(re.search(r"dasar\s+hukum|landasan\s+hukum|dasar\s+pelaksanaan", judul, re.I))
        for kal in kalimat_dari(teks):
            ada = False
            for jenis, pola in POLA_PN:
                for m in pola.finditer(kal):
                    k = ("pn", int(m[1]), kal)
                    if k not in seen:
                        seen.add(k)
                        ada = True
                        out.append({"jenis": jenis, "nomor": int(m[1]), "pn": int(m[1]), "kutipan": kal, "section": judul})
            if not dasar:
                for r in cari_rujukan(kal):
                    if r["jenis"].startswith(JENIS_DIREKTIF) and ("dir", r["regulasi_id"]) not in seen:
                        seen.add(("dir", r["regulasi_id"]))
                        ada = True
                        out.append({"jenis": "direktif", "regulasi_id": r["regulasi_id"], "kutipan": kal, "section": judul,
                                    "teks_rujukan": r["teks"]})
            if not ada and POLA_TANPA_NOMOR.search(kal) and ("tn", kal) not in seen:
                seen.add(("tn", kal))
                out.append({"jenis": "tanpa_nomor", "kutipan": kal, "section": judul})
    return out


def regulasi_dari_judul(judul):
    """Judul dokumen acuan -> regulasi_id rujukan pertamanya (None bila judul tidak memuat rujukan peraturan)."""
    r = cari_rujukan(judul or "")
    return r[0]["regulasi_id"] if r else None


# --- kontrak slot rujukan di top_k (dipakai retrieval_engine, references, adaptor_llm) ---------------------------------
RUJUKAN_SLOT = 1  # slot top_k untuk acuan jalur rujukan (II.A.1): ada rujukan -> (final_k - 1) narasi + 1 rujukan


def item_rujukan(k):
    """Item top_k dari slot rujukan (retrieval_engine.gabung_rujukan): kunci peringkat ada dan keduanya None.
    Item tanpa kunci peringkat sama sekali dianggap narasi; hasil BM25 saja (peringkat_bm25 terisi) juga narasi."""
    return "peringkat_dense" in k and k["peringkat_dense"] is None and k.get("peringkat_bm25", 0) is None
