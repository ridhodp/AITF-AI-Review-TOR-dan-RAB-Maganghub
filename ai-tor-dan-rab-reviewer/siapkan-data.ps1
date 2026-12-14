# Isi data awal Jeli (akun superadmin/rocan1/satker1, Master RO contoh, checklist bawaan).
# Jalankan setelah "docker compose up --build -d" dan container api berstatus healthy:
#   powershell -ExecutionPolicy Bypass -File .\siapkan-data.ps1
# Password akun baru ditampilkan sekali dan disimpan di akun-awal.txt (tidak ikut ke Git).
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

docker compose cp siapkan-data.py api:/tmp/siapkan-data.py
if ($LASTEXITCODE -ne 0) { Write-Error "Container api belum jalan. Jalankan dulu: docker compose up --build -d" }

docker compose exec -T api python /tmp/siapkan-data.py | Tee-Object -FilePath akun-awal.txt
if ($LASTEXITCODE -ne 0) { Write-Error "Pengisian data gagal; lihat pesan di atas." }
