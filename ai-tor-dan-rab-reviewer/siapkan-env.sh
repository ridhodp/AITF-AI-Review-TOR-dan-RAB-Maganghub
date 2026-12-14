#!/bin/sh
# Membuat .env dari .env.example dan mengisi POSTGRES_PASSWORD, REDIS_PASSWORD, dan JWT_SECRET
# dengan teks acak 64 karakter hex. Pengaturan AI sudah terisi di .env.example.
# Pemakaian (Linux/macOS/Git Bash, dari folder ini):  sh siapkan-env.sh
set -e
cd "$(dirname "$0")"

if [ -f .env ]; then
  echo ".env sudah ada; tidak diubah. Hapus dulu bila ingin membuat ulang."
  exit 0
fi

secret() { openssl rand -hex 32; }

sed -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(secret)|" \
    -e "s|^REDIS_PASSWORD=.*|REDIS_PASSWORD=$(secret)|" \
    -e "s|^JWT_SECRET=.*|JWT_SECRET=$(secret)|" \
    .env.example > .env
chmod 600 .env
echo ".env dibuat. Jalankan: docker compose up --build -d"
