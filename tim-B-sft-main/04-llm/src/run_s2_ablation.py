"""Mesin ablation S2 (vLLM): satu model, beberapa varian prompt dan batas B, TOR set uji S2.

python run_s2_ablation.py --key qwen3-8b --hf Qwen/Qwen3-8B --varian P1_per_k,P2_satu_ciri --B median,p95 --bundle /content/s2 --out /content/s2_out --thinking_off
B dari stats.json bundel: median (default, keputusan Radis) atau p95 input TOR S2. Satu kali ulang untuk jawaban gagal cek/terpotong.
Keluaran per konfigurasi <out>/<key>_<varian>_B<mode>/: calls.jsonl, final.jsonl (kategori per TOR), summary.json.
"""
import argparse, json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ablation_core as C
import s2_ablation as S

ULANG = "Jawaban sebelumnya belum dapat diterima: {}. Jawab ulang JSON lengkap sesuai bentuk jawaban; bukti hanya dari evidence TOR dengan evidence_id dan bagian yang sama."
PENDEK = "Jawaban sebelumnya terpotong karena terlalu panjang. Tulis ulang JSON lengkap: hanya bukti yang relevan, isi tiap bukti satu kalimat pendek."


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key"); ap.add_argument("--hf"); ap.add_argument("--varian", default=",".join(S.VARIAN)); ap.add_argument("--B", default="median")
    ap.add_argument("--bundle"); ap.add_argument("--out"); ap.add_argument("--docs", default=None)
    ap.add_argument("--max_model_len", type=int, default=12288); ap.add_argument("--max_tokens", type=int, default=2048)
    ap.add_argument("--gpu_util", type=float, default=0.88); ap.add_argument("--extra", default="{}"); ap.add_argument("--thinking_off", action="store_true")
    a = ap.parse_args()
    stats = json.load(open(os.path.join(a.bundle, "stats.json")))["ringkasan"]["tor_s2"]
    docs = json.load(open(a.docs)) if a.docs else sorted(json.load(open(os.path.join(a.bundle, "labels.json"))))
    data = {d: json.load(open(os.path.join(a.bundle, "inputs", d + ".json"))) for d in docs}
    from vllm import LLM, SamplingParams
    t0 = time.time()
    llm = LLM(model=a.hf, max_model_len=a.max_model_len, gpu_memory_utilization=a.gpu_util, seed=0, **json.loads(a.extra))
    load_s = time.time() - t0
    sp = SamplingParams(temperature=0, max_tokens=a.max_tokens)
    kw = {"chat_template_kwargs": {"enable_thinking": False}} if a.thinking_off else {}

    def gen(msgs):
        if not msgs:
            return [], 0.0
        t = time.time()
        outs = llm.chat(msgs, sp, use_tqdm=False, **kw)
        return [(o.outputs[0].text, len(o.prompt_token_ids), len(o.outputs[0].token_ids), o.outputs[0].finish_reason) for o in outs], time.time() - t

    for mode in a.B.split(","):
        B = {k: v[mode] for k, v in stats.items()}
        for varian in a.varian.split(","):
            od = os.path.join(a.out, f"{a.key}_{varian}_B{mode}")
            if os.path.exists(os.path.join(od, "summary.json")):
                print("lewati", od); continue
            os.makedirs(od, exist_ok=True)
            spec = []
            for d, doc in data.items():
                for u in S.rencana(doc, varian, B):
                    for i, w in enumerate(u["win"], 1):
                        spec.append((d, u, i, len(u["win"]), S.pesan(d, varian, u, w, (i, len(u["win"])))))
            res, tA = gen([s[4] for s in spec])
            calls = []
            for (d, u, i, k, m), (txt, ti, to, fin) in zip(spec, res):
                out = C.parse_json(txt)
                err = S.cek(varian, u["unit"], out, u["tor"] + u["ref"]) + (["TERPOTONG"] if fin == "length" else [])
                calls.append({"doc": d, "unit": u["unit"], "jendela": i, "n_jendela": k, "messages": m, "raw": txt, "tok_in": ti, "tok_out": to,
                              "parsed": out, "errors": sorted(set(err)), "role": "awal"})
            idx = [j for j, c in enumerate(calls) if c["errors"]]
            msgsC = [calls[j]["messages"] + [{"role": "assistant", "content": calls[j]["raw"]},
                     {"role": "user", "content": PENDEK if "TERPOTONG" in calls[j]["errors"] else ULANG.format(", ".join(calls[j]["errors"]))}] for j in idx]
            resC, tC = gen(msgsC)
            akhir = list(range(len(calls)))
            for j, m, (txt, ti, to, fin) in zip(idx, msgsC, resC):
                u = spec[j][1]; out = C.parse_json(txt)
                err = S.cek(varian, u["unit"], out, u["tor"] + u["ref"]) + (["TERPOTONG"] if fin == "length" else [])
                calls.append({**calls[j], "messages": m, "raw": txt, "tok_in": ti, "tok_out": to, "parsed": out, "errors": sorted(set(err)),
                              "role": "ulang", "errors_awal": calls[j]["errors"]})
                if len(err) <= len(calls[j]["errors"]):
                    akhir[j] = len(calls) - 1
            hasil = {}
            for j, (d, u, i, k, m) in enumerate(spec):
                c = calls[akhir[j]]
                hasil.setdefault(d, {}).setdefault(u["unit"], []).append((c["parsed"], c["errors"]))
            with open(os.path.join(od, "calls.jsonl"), "w") as f:
                for r in calls:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
            with open(os.path.join(od, "final.jsonl"), "w") as f:
                for d in docs:
                    kat, tanda = S.putuskan(varian, hasil[d])
                    f.write(json.dumps({"doc": d, "kategori": kat, "tanda": tanda, "calls": sum(1 for c in calls if c["doc"] == d)}, ensure_ascii=False) + "\n")
            summ = {"key": a.key, "varian": varian, "B": mode, "B_nilai": B, "docs": len(docs), "calls": len(calls), "load_s": round(load_s, 1),
                    "waktu_s": round(tA + tC, 1), "tok_in": sum(c["tok_in"] for c in calls), "tok_out": sum(c["tok_out"] for c in calls),
                    "max_tok_in": max(c["tok_in"] for c in calls), "terpotong": sum("TERPOTONG" in c["errors"] for c in calls)}
            json.dump(summ, open(os.path.join(od, "summary.json"), "w"), indent=1)
            print(json.dumps(summ))


if __name__ == "__main__":
    main()
