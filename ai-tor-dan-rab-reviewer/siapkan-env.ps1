# Membuat .env dari .env.example dan mengisi POSTGRES_PASSWORD, REDIS_PASSWORD, dan JWT_SECRET
# dengan teks acak 64 karakter hex. Pengaturan AI sudah terisi di .env.example.
# Pemakaian (PowerShell, dari folder ini):  powershell -ExecutionPolicy Bypass -File .\siapkan-env.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (Test-Path .env) {
    Write-Host ".env sudah ada; tidak diubah. Hapus dulu bila ingin membuat ulang."
    exit 0
}

function New-Secret {
    $bytes = New-Object byte[] 32
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    -join ($bytes | ForEach-Object { $_.ToString("x2") })
}

$text = [System.IO.File]::ReadAllText((Join-Path $PSScriptRoot ".env.example"))
foreach ($key in "POSTGRES_PASSWORD", "REDIS_PASSWORD", "JWT_SECRET") {
    $text = [regex]::Replace($text, "(?m)^$key=.*$", "$key=$(New-Secret)")
}
[System.IO.File]::WriteAllText((Join-Path $PSScriptRoot ".env"), $text, (New-Object System.Text.UTF8Encoding($false)))
Write-Host ".env dibuat. Jalankan: docker compose up --build -d"
