#!/usr/bin/env bash
# Deploy otomatis di VPS bersama Komdigi; dijalankan GitHub Actions lewat kunci SSH
# khusus yang di server dikunci ke skrip ini (forced command, lihat docs/deploy.md).
#   stdin                 : tar kode dari `git archive`
#   SSH_ORIGINAL_COMMAND  : SHA commit yang di-deploy
# Salinan yang dijalankan ada di /workspaceugm/timb/deploy.sh (di luar folder aplikasi,
# agar tidak tertimpa saat deploy); perubahan di sini harus disalin manual ke sana.
set -euo pipefail

ROOT=/workspaceugm/timb
APP=$ROOT/tor-rab-ai-reviewer

sha=${SSH_ORIGINAL_COMMAND:-}
[[ $sha =~ ^[0-9a-f]{40}$ ]] || { echo "Ditolak: argumen harus SHA commit 40 karakter" >&2; exit 2; }

exec 9>"$ROOT/deploy.lock"
flock -n 9 || { echo "Deploy lain sedang berjalan" >&2; exit 1; }

# Kode baru disiapkan di folder terpisah; folder yang berjalan baru diganti bila konfigurasinya valid.
rm -rf "$APP.new"
mkdir "$APP.new"
tar -x -C "$APP.new"
cp -p "$APP/.env" "$APP.new/.env"
echo "$sha" > "$APP.new/REVISION"
(cd "$APP.new" && docker compose config --quiet)

rm -rf "$APP.prev"
mv "$APP" "$APP.prev"
mv "$APP.new" "$APP"
cd "$APP"

docker compose up -d --build
for _ in $(seq 1 36); do
  if curl -fsS -m 5 "http://127.0.0.1:${APP_PORT:-8081}/health" > /dev/null; then
    docker compose ps --format '{{.Service}}\t{{.Status}}'
    echo "Deploy ${sha:0:7} selesai"
    exit 0
  fi
  sleep 5
done
docker compose ps --format '{{.Service}}\t{{.Status}}'
docker compose logs --tail 40 migrate api >&2
echo "Deploy ${sha:0:7}: health check gagal setelah 3 menit" >&2
exit 1
