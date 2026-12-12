# test_all.ps1 — uji seluruh rantai pipeline sintesa TOR berlabel di Windows (PowerShell).
# 8 pemeriksaan, ringkasan PASS/FAIL, exit 0 hanya kalau SEMUA lulus.
#
# Pakai:  .\test_all.ps1              (pakai data contoh + hasil baru di out-dummy)
#         .\test_all.ps1 -Fresh       (hapus dulu out-dummy & hasil lama)
# Bila diblokir ExecutionPolicy:
#         powershell -ExecutionPolicy Bypass -File .\test_all.ps1

param([switch]$Fresh)

$ErrorActionPreference = "Stop"
$script:results = @()
$script:gagal = 0

function Catatan([string]$status, [string]$msg) {
    $script:results += "[$status] $msg"
    Write-Host "  [$status] $msg"
}

# --- pilih interpreter: venv kalau ada, kalau tidak python global ---
$VenvPy = Join-Path (Get-Location) ".venv\Scripts\python.exe"
if (Test-Path $VenvPy) { $Py = $VenvPy } else { $Py = "python" }

if ($Fresh) {
    if (Test-Path "out-dummy") { Remove-Item -Recurse -Force "out-dummy" }
    Write-Host "out-dummy dihapus (-Fresh)"
}

Write-Host "== 1/8 selftest gerbang masking =="
& $Py check_masking.py --selftest
if ($LASTEXITCODE -eq 0) { Catatan PASS "gate masking andal (selftest)" }
else { Catatan FAIL "selftest gate masking"; $script:gagal++ }

Write-Host "== 2/8 gerbang atas dokumen dummy =="
& $Py check_masking.py --dir contoh-masked
if ($LASTEXITCODE -eq 0) { Catatan PASS "3 dokumen dummy DITERIMA gate" }
else { Catatan FAIL "gate menolak dokumen dummy yang seharusnya lolos"; $script:gagal++ }

Write-Host "== 3/8 ingest dokumen dummy -> basis.json =="
$basisTmp = Join-Path $env:TEMP "tor-basis.json"
& $Py ingest_masked.py --dir contoh-masked --out $basisTmp
if ($LASTEXITCODE -eq 0 -and (Test-Path $basisTmp)) { Catatan PASS "3 basis terbaca dari dokumen dummy" }
else { Catatan FAIL "ingest gagal membaca dokumen dummy"; $script:gagal++ }

Write-Host "== 4/8 generate dataset =="
$out = & $Py generate_demo.py --basis-file $basisTmp --out-dir out-dummy 2>&1
$outText = ($out | ForEach-Object { "$_" }) -join " "
if ($LASTEXITCODE -eq 0 -and $outText -match "LOLOS=45 REVISI=45") {
    Catatan PASS "90 record, rasio 50:50"
} else {
    Catatan FAIL "generate (harus 90 record, LOLOS=45 REVISI=45): $outText"; $script:gagal++
}

Write-Host "== 5/8 QA otomatis =="
& $Py validate.py --dir out-dummy --sample-n 40 --sample-out out-dummy/samples --report out-dummy/qa-report.md
if ($LASTEXITCODE -eq 0) { Catatan PASS "validator: 0 ERROR, semua gerbang mutu lulus" }
else { Catatan FAIL "validator menemukan ERROR"; $script:gagal++ }

Write-Host "== 6/8 verifikasi independen =="
Push-Location out-dummy
& $Py ..\verify_fixtures.py --dir .
$rcVerify = $LASTEXITCODE
Pop-Location
if ($rcVerify -eq 0) { Catatan PASS "semua cacat terbukti + 3 kontrol-negatif" }
else { Catatan FAIL "verifikasi independen"; $script:gagal++ }

Write-Host "== 7/8 kontrol negatif: dokumen cacat harus DITOLAK =="
$negDir = Join-Path $env:TEMP "tor-negatif"
New-Item -ItemType Directory -Force -Path $negDir | Out-Null
$badDoc = Join-Path $negDir "tor-2026-201.txt"
# Sengaja cacat: TANPA placeholder (bocor masking) + RAB tidak terjumlah (60jt != 80jt)
$isi = @"
TERMS OF REFERENCE
Pelaksanaan Modernisasi Arsip Tahun 2026
1. Dasar Hukum: Keputusan Kepala Dinas Nomor 12 Tahun 2026.
2. Latar Belakang: kebutuhan modernisasi pengelolaan arsip daerah meningkat.
3. Maksud dan Tujuan: mewujudkan tata kelola arsip yang tertib dan akuntabel.
4. Kurun Waktu: kegiatan dilaksanakan selama 4 bulan.
5. Sistem Pengadaan: pelaksanaan dengan penyedia jasa.
6. Sumber Dana: APBD.
7. Anggaran: total kegiatan adalah Rp80.000.000 (sesuai rincian RAB terlampir).
8. Output: laporan akhir.
RAB
522131|Jasa konsultansi bulan ke-1|1|bulan|45.000.000|45.000.000
522131|Jasa konsultansi bulan ke-2|1|bulan|45.000.000|45.000.000
"@
$isi | Out-File -FilePath $badDoc -Encoding utf8
& $Py check_masking.py --file $badDoc | Out-Null
if ($LASTEXITCODE -eq 1) { Catatan PASS "gate menolak dokumen tanpa masking" }
else { Catatan FAIL "gate MENERIMA dokumen bocor (harusnya ditolak)"; $script:gagal++ }
& $Py ingest_masked.py --file $badDoc --out (Join-Path $negDir "basis.json") | Out-Null
if ($LASTEXITCODE -eq 1) { Catatan PASS "ingest menolak RAB yang tidak terjumlah" }
else { Catatan FAIL "ingest MENERIMA RAB rusak (harusnya ditolak)"; $script:gagal++ }

Write-Host ""
Write-Host "== 8/8 alur dokumen nyata: DOCX -> md -> basis -> dataset =="
& $Py tor_extractor.py docs-nyata docs-nyata\md > $env:TEMP\t8a.log 2>&1
if ($LASTEXITCODE -eq 0) {
  & $Py build_basis_from_md.py --dir docs-nyata\md --out docs-nyata\basis.json > $env:TEMP\t8b.log 2>&1
}
if ($LASTEXITCODE -eq 0) {
  & $Py generate_demo.py --basis-file docs-nyata\basis.json --out-dir docs-nyata\out > $env:TEMP\t8c.log 2>&1
}
if ($LASTEXITCODE -eq 0) {
  & $Py validate.py --dir docs-nyata\out > $env:TEMP\t8d.log 2>&1
}
if ($LASTEXITCODE -eq 0) {
  Catatan PASS "alur nyata: DOCX -> md -> basis -> dataset -> validator 0 ERROR"
} else {
  Catatan FAIL "alur dokumen nyata"
  Get-Content $env:TEMP\t8*.log -Tail 4
}

Write-Host "================ RINGKASAN ================"
foreach ($r in $script:results) { Write-Host "  $r" }
Write-Host "==========================================="
Write-Host "  $($script:results.Count - $script:gagal)/$($script:results.Count) lulus"
if ($script:gagal -gt 0) { exit 1 } else { exit 0 }
