#!/usr/bin/env bash
# test_all.sh — jalankan seluruh rantai uji pipeline sintesa TOR berlabel.
# 8 pemeriksaan, ringkasan PASS/FAIL, exit 0 hanya kalau SEMUA lulus.
#
# Pakai: ./test_all.sh          (asumsikan .venv sudah disiapkan)
#        ./test_all.sh --fresh  (bersihkan hasil lama dulu)

set -u
cd "$(dirname "$0")"

PY=".venv/bin/python"
[ -x "$PY" ] || PY="python3"

declare -a NAMA HASIL
TOTAL=0; LULUS=0

catatan() {  # catatan <status> <nama>
    TOTAL=$((TOTAL+1))
    [ "$1" = "PASS" ] && LULUS=$((LULUS+1))
    NAMA+=("$2"); HASIL+=("$1")
    printf '  [%s] %s\n' "$1" "$2"
}

if [ "${1:-}" = "--fresh" ]; then
    rm -rf out-dummy basis.json samples qa-report.md train.jsonl dev.jsonl test.jsonl
fi

echo "== 1/8 selftest gerbang masking =="
if $PY check_masking.py --selftest > /tmp/t1.log 2>&1; then catatan PASS "gate masking andal (selftest)"; else catatan FAIL "selftest gate gagal"; sed 's/^/    /' /tmp/t1.log; fi

echo "== 2/8 gerbang atas dokumen dummy =="
if $PY check_masking.py --dir contoh-masked > /tmp/t2.log 2>&1; then catatan PASS "3 dokumen dummy DITERIMA gate"; else catatan FAIL "dokumen dummy ditolak gate"; sed 's/^/    /' /tmp/t2.log; fi

echo "== 3/8 ingest dokumen dummy -> basis.json =="
if $PY ingest_masked.py --dir contoh-masked --out basis.json > /tmp/t3.log 2>&1 && grep -q "3 basis ditulis" /tmp/t3.log; then catatan PASS "3 basis terbaca dari dokumen dummy"; else catatan FAIL "ingest gagal"; sed 's/^/    /' /tmp/t3.log; fi

echo "== 4/8 generate dataset =="
if $PY generate_demo.py --basis-file basis.json --out-dir out-dummy > /tmp/t4.log 2>&1 && grep -q "LOLOS=45 REVISI=45" /tmp/t4.log; then catatan PASS "90 record, rasio 50:50"; else catatan FAIL "generate gagal / rasio tidak 50:50"; sed 's/^/    /' /tmp/t4.log; fi

echo "== 5/8 QA otomatis =="
if $PY validate.py --dir out-dummy --sample-n 40 --sample-out out-dummy/samples --report out-dummy/qa-report.md > /tmp/t5.log 2>&1; then catatan PASS "validator: 0 ERROR, semua gerbang mutu lulus"; else catatan FAIL "validator menemukan ERROR"; sed 's/^/    /' /tmp/t5.log; fi

echo "== 6/8 verifikasi independen =="
if ( cd out-dummy && ../$PY ../verify_fixtures.py --dir . ) > /tmp/t6.log 2>&1; then catatan PASS "semua cacat terbukti + 3 kontrol-negatif"; else catatan FAIL "verifikasi independen gagal"; sed 's/^/    /' /tmp/t6.log; fi

echo "== 7/8 kontrol negatif: dokumen cacat harus DITOLAK =="
mkdir -p /tmp/dummy-buruk
cat > /tmp/dummy-buruk/tor-2026-201.txt <<'EOF'
TERMS OF REFERENCE
Pelaksanaan Modernisasi Arsip Tahun 2026
1. Dasar Hukum: Keputusan Kepala Dinas Arsip Daerah Nomor 900/2026.
4. Kurun Waktu: kegiatan dilaksanakan selama 4 bulan.
7. Anggaran: total kegiatan adalah Rp80.000.000 (sesuai rincian RAB terlampir).
RAB
522131|Jasa konsultansi|4|bulan|20.000.000|80.000.000
521211|Rapat koordinasi|2|kali|5.000.000|10.000.000
EOF
GATE=0; ING=0
$PY check_masking.py --file /tmp/dummy-buruk/tor-2026-201.txt > /tmp/t7a.log 2>&1 || GATE=1
$PY ingest_masked.py --file /tmp/dummy-buruk/tor-2026-201.txt --out /tmp/dummy-buruk/x.json > /tmp/t7b.log 2>&1 || ING=1
if [ "$GATE" = 1 ] && [ "$ING" = 1 ]; then
    catatan PASS "dokumen tanpa masking + RAB rusak DITOLAK (gate dan ingest)"
else
    catatan FAIL "dokumen cacat tidak ditolak (gate=$GATE ingest=$ING)"
fi

echo
echo "== 8/8 alur dokumen nyata: DOCX -> md -> basis -> dataset =="
if $PY tor_extractor.py docs-nyata docs-nyata/md > /tmp/t8a.log 2>&1 \
   && $PY build_basis_from_md.py --dir docs-nyata/md --out docs-nyata/basis.json > /tmp/t8b.log 2>&1 \
   && $PY generate_demo.py --basis-file docs-nyata/basis.json --out-dir docs-nyata/out > /tmp/t8c.log 2>&1 \
   && $PY validate.py --dir docs-nyata/out > /tmp/t8d.log 2>&1; then
  catatan PASS "alur nyata: DOCX -> md -> basis -> dataset -> validator 0 ERROR"
else
  catatan FAIL "alur dokumen nyata"; tail -4 /tmp/t8*.log
fi

echo "================ RINGKASAN ================"
for i in "${!NAMA[@]}"; do printf '  [%s] %s\n' "${HASIL[$i]}" "${NAMA[$i]}"; done
echo "==========================================="
printf '  %d/%d lulus\n' "$LULUS" "$TOTAL"
[ "$LULUS" -eq "$TOTAL" ]
