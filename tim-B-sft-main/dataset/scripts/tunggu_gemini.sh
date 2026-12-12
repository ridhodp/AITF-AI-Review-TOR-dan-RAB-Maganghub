#!/bin/zsh
# Tunggu Gemini (9Router antigravity) pulih, lalu jalankan fix_v9.py dan cek ulang. Maks 12 jam, cek tiap 15 menit.
cd "$(dirname "$0")"
LOG=../v9/logs/tunggu_gemini.log
for i in $(seq 1 48); do
  if python3 -I -c "
import sys; sys.path.insert(0,'.')
import gen_v9 as G
G.http_call('ag/gemini-3.8-flash-high',[{'role':'user','content':'Jawab satu kata: ok'}],50,0)" >/dev/null 2>&1; then
    echo "$(date '+%F %T') Gemini OK, jalankan fix" >> $LOG
    python3 -I fix_v9.py --workers 2 >> ../v9/logs/fix_20261120.out 2>&1
    sisa=$(python3 -I fix_v9.py --dry 2>/dev/null | python3 -I -c "import sys,re;t=sys.stdin.read();m=re.search(r'di (\d+) dokumen; sudah selesai (\d+)',t);print(int(m.group(1))-int(m.group(2)) if m else -1)")
    echo "$(date '+%F %T') selesai satu putaran, sisa dokumen $sisa" >> $LOG
    if [ "$sisa" = "0" ]; then break; fi
  else
    echo "$(date '+%F %T') Gemini belum pulih" >> $LOG
  fi
  sleep 900
done
python3 -I cek_v9.py "$(cd ../.. && pwd)" /private/tmp/claude-501/-Users-rpurusa-Downloads-aitf--claude-worktrees-llm-section-review-c565e2/6b8e909c-4f45-43b1-aa07-407b8d121b0f/scratchpad/kel/kelompok_out > ../v9/cek_setelah_fix.out 2>&1
echo "$(date '+%F %T') cek ulang selesai" >> $LOG
