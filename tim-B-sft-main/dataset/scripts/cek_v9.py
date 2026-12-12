"""Cek ulang dataset v9: duplikat (identitas, kalimat, bagian), kemiripan dengan TOR asli dan data teman, mutu dokumen."""
import json, glob, re, sys, collections, os

ROOT, KEL = sys.argv[1], sys.argv[2]
V9 = f"{ROOT}/dataset/v9"
norm = lambda s: re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s.lower())).strip()


def sents(t):
    out = []
    for s in re.split(r"(?<=[.!?;])\s+|\n+", t):
        n = norm(s)
        if len(n.split()) >= 10:
            out.append(n)
    return out


def sh(t, k=5):
    w = norm(t).split()
    return {" ".join(w[i:i + k]) for i in range(max(0, len(w) - k + 1))}


man = {json.loads(l)["document_id"]: json.loads(l) for l in open(f"{V9}/manifest.jsonl")}
docs = {}
for p in sorted(glob.glob(f"{V9}/docs/*.json")):
    d = json.load(open(p)); docs[d["document_id"]] = d
fam = {i: man[i]["family"] if i in man else i.split("-")[1] for i in docs}
print(f"v9 docs {len(docs)}, keluarga {len(set(fam.values()))}, manifest {len(man)}")

real = {}
for p in glob.glob(f"{ROOT}/dataset/extracted/*.json"):
    d = json.load(open(p)); real[os.path.basename(p)] = d["sections"]
kel = []
for l in open(f"{KEL}/sections.jsonl"):
    r = json.loads(l)
    u = r["user"]; body = u.split("\nBagian:", 1)[-1] if "\nBagian:" in u else u
    kel.append((r["sumber"], r["tor_asal"], body))
print(f"TOR asli {len(real)}, bagian teman {len(kel)}")

# ---------- A. identitas
def field(t, key):
    m = re.search(key + r"[^:\n]*:\s*([^\n]+)", t, re.I)
    return norm(m.group(1)) if m else None

ident = collections.defaultdict(list)
for i, d in docs.items():
    cover = d["sections"][0]["teks"]
    lines = [x.strip() for x in cover.split("\n") if x.strip()]
    judul = norm(lines[1]) if len(lines) > 1 else ""
    ro = field(cover, r"Rincian Output") or field(cover, r"\bRO\b")
    ident[("judul", judul)].append(i)
    if ro: ident[("ro", ro)].append(i)
print("\n== A. Identitas ganda lintas keluarga")
na = 0
for (k, v), ids in ident.items():
    fams = {fam[i] for i in ids}
    if len(fams) > 1:
        na += 1; print(f"  {k}: {v[:90]!r} -> {ids}")
print(f"  total {na}")
noro = [i for i, d in docs.items() if not field(d['sections'][0]['teks'], r"Rincian Output")]
print(f"  dokumen tanpa baris 'Rincian Output' di sampul: {len(noro)} {noro[:8]}")

# ---------- B. kalimat
print("\n== B. Kalimat (>=10 kata) yang sama persis")
s2d = collections.defaultdict(set)
for i, d in docs.items():
    for s in d["sections"]:
        for x in sents(s["teks"]): s2d[x].add(i)
cross = {s: ids for s, ids in s2d.items() if len({fam[i] for i in ids}) > 1}
docs_hit = collections.Counter(i for ids in cross.values() for i in ids)
print(f"  kalimat unik v9: {len(s2d)}; dipakai >1 keluarga: {len(cross)} ({len(cross)/len(s2d):.1%})")
print(f"  dokumen yang punya kalimat bersama keluarga lain: {len(docs_hit)}")
for s, ids in sorted(cross.items(), key=lambda x: -len(x[1]))[:12]:
    print(f"   [{len(ids)} dok] {s[:130]}")

rs = set()
for secs in real.values():
    for s in secs: rs.update(sents(s["teks"]))
ks = collections.defaultdict(set)
for src, asal, body in kel:
    for x in sents(body): ks[x].add(asal)
vr = [s for s in s2d if s in rs]; vk = [s for s in s2d if s in ks]
print(f"  kalimat v9 yang sama persis dengan TOR asli: {len(vr)}; dokumen terkena: {len({i for s in vr for i in s2d[s]})}")
for s in sorted(vr, key=lambda s: -len(s2d[s]))[:8]: print(f"   [{len(s2d[s])} dok] {s[:130]}")
print(f"  kalimat v9 yang sama persis dengan data teman: {len(vk)}")
for s in vk[:5]: print(f"   {s[:130]}")

# ---------- C. containment per bagian
print("\n== C. Bagian yang isinya tersalin (containment shingle 5-kata)")
secs = [(i, s["bagian"], sh(s["teks"])) for i, d in docs.items() for s in d["sections"] if len(s["teks"].split()) >= 40]
rsecs = [(k, s["bagian"], sh(s["teks"])) for k, ss in real.items() for s in ss if len(s["teks"].split()) >= 40]
idx = collections.defaultdict(set)
for n, (_, _, S) in enumerate(secs):
    for g in S: idx[g].add(n)
ridx = collections.defaultdict(set)
for n, (_, _, S) in enumerate(rsecs):
    for g in S: ridx[g].add(n)

def best(S, index, skip=lambda n: False):
    c = collections.Counter(n for g in S for n in index.get(g, ()) if not skip(n))
    if not c: return 0, None
    n, k = c.most_common(1)[0]; return k / len(S), n

hi_v9, hi_real, var = [], [], []
for n, (i, b, S) in enumerate(secs):
    if not S: continue
    c, m = best(S, idx, lambda x, n=n, i=i: x == n or fam[secs[x][0]] == fam[i])
    if c >= 0.3: hi_v9.append((c, i, b, secs[m][0], secs[m][1]))
    c, m = best(S, ridx)
    if c >= 0.2: hi_real.append((c, i, b, rsecs[m][0], rsecs[m][1]))
    if man.get(i, {}).get("varian", 0):
        c, m = best(S, idx, lambda x, n=n, i=i: x == n or fam[secs[x][0]] != fam[i] or secs[x][0] == i)
        var.append((c, i, b))
print(f"  bagian dinilai: {len(secs)}")
print(f"  bagian v9 >=30% sama dengan bagian keluarga lain: {len(hi_v9)}")
for x in sorted(hi_v9, reverse=True)[:10]: print(f"   {x[0]:.2f} {x[1]} [{x[2][:30]}] ~ {x[3]} [{x[4][:30]}]")
print(f"  bagian v9 >=20% sama dengan bagian TOR asli: {len(hi_real)}")
for x in sorted(hi_real, reverse=True)[:10]: print(f"   {x[0]:.2f} {x[1]} [{x[2][:30]}] ~ {x[3][:30]} [{x[4][:30]}]")
if var:
    vc = sorted(c for c, _, _ in var)
    print(f"  varian vs varian lain sekeluarga: {len(var)} bagian, median {vc[len(vc)//2]:.2f}, >=0.5: {sum(c>=0.5 for c in vc)}, >=0.8: {sum(c>=0.8 for c in vc)}")
    for x in sorted(var, reverse=True)[:6]: print(f"   {x[0]:.2f} {x[1]} [{x[2][:40]}]")

# ---------- D. mutu
print("\n== D. Mutu dokumen")
ART = re.compile(r"lorem|todo|sebagai (model|ai)\b|berikut (adalah|ini) (tor|kak|dokumen)|```|\bnote:|\binsert\b|\{\{|\}\}|\bxxx\b|\.\.\.\.", re.I)
probs = collections.defaultdict(list)
words = {}
for i, d in docs.items():
    T = "\n".join(s["teks"] for s in d["sections"]); words[i] = len(T.split())
    for s in d["sections"]:
        if len(s["teks"].split()) < 8: probs["bagian hampir kosong (<8 kata)"].append(f"{i}:{s['bagian'][:25]}")
    heads = [norm(s["bagian"]) for s in d["sections"]]
    if len(heads) != len(set(heads)): probs["judul bagian ganda"].append(i)
    m = ART.search(T)
    if m: probs["artefak teks"].append(f"{i}:{m.group(0)!r}")
    ss = [x for s in d["sections"] for x in sents(s["teks"])]
    dup = [x for x, c in collections.Counter(ss).items() if c > 1]
    if dup: probs["kalimat berulang dalam dokumen"].append(f"{i}({len(dup)})")
    y = re.search(r"TAHUN ANGGARAN\s+(\d{4})", d["sections"][0]["teks"], re.I)
    if i in man and y and int(y.group(1)) != man[i]["tahun"]: probs["tahun sampul != manifest"].append(f"{i}:{y.group(1)}/{man[i]['tahun']}")
    if not y: probs["sampul tanpa TAHUN ANGGARAN"].append(i)
    if i not in man: probs["tidak ada di manifest"].append(i)
    if len(d["sections"]) < 5: probs["bagian < 5"].append(f"{i}({len(d['sections'])})")
for k, v in probs.items(): print(f"  {k}: {len(v)}  {v[:8]}")
w = sorted(words.values()); print(f"  kata/dokumen: min {w[0]}, median {w[len(w)//2]}, maks {w[-1]}")
labs = collections.Counter(json.dumps(man[i]["label"], sort_keys=True) for i in docs if i in man)
print(f"  kombinasi label unik: {len(labs)} dari {len(docs)}")

TEMPLATE = {"when samar": r"sesuai kebutuhan dan ketersediaan anggaran", "a1 umum_saja": r"mendukung pembangunan nasional dan transformasi digital",
            "who umum": r"berbagai pihak terkait", "how samar": r"ditetapkan kemudian sesuai ketentuan", "risk generik": r"diminimalkan melalui koordinasi"}
print("  frasa template spesifikasi lama:", {k: sum(1 for d in docs.values() if re.search(p, " ".join(s["teks"] for s in d["sections"]), re.I)) for k, p in TEMPLATE.items()})
