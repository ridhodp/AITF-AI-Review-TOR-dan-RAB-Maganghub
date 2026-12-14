#!/bin/sh
# Isi data awal Jeli (akun superadmin/rocan1/satker1, Master RO contoh, checklist bawaan).
# Jalankan setelah "docker compose up --build -d" dan container api berstatus healthy:
#   sh siapkan-data.sh
# Password akun baru ditampilkan sekali dan disimpan di akun-awal.txt (tidak ikut ke Git).
set -e
cd "$(dirname "$0")"

docker compose cp siapkan-data.py api:/tmp/siapkan-data.py
docker compose exec -T api python /tmp/siapkan-data.py | tee akun-awal.txt
chmod 600 akun-awal.txt
