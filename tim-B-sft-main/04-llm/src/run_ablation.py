"""Mesin ablation v4 (vLLM), versi sederhana: satu model, beberapa ambang B, semua dokumen bundel.

python run_ablation.py --key qwen3-8b --hf Qwen/Qwen3-8B --B 2000,6000 --bundle /content/abl --out /content/abl_out --thinking_off
Tahap per konfigurasi: (A) penilai per jendela untuk S1 dan satu call S2 (semua kategori) per jendela, (C) satu kali ulang untuk jawaban yang gagal verifier
atau terpotong, lalu kode menggabung jendela dengan operator logika (ablation_core.gabung).
Keluaran per konfigurasi <out>/<key>_B<B>/: calls.jsonl (semua call), final.jsonl (per pertanyaan), summary.json.
"""
import argparse, json, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ablation_core as C

ULANG_S2 = ("Jawaban sebelumnya belum dapat diterima: {}. Jawab ulang JSON lengkap dengan ciri K1, K2, K3; ada=true wajib punya bukti TOR "
            "dengan evidence_id dan bagian yang sama dengan evidence.")
TERPOTONG = ("Jawaban sebelumnya terpotong karena terlalu panjang. Tulis ulang JSON lengkap: hanya bukti yang relevan dengan rubrik, "
             "isi tiap bukti satu kalimat pendek.")


def gpu_mem():
    try:
        return subprocess.run(["nvidia-smi", "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader"],
                              capture_output=True, text=True).stdout.strip()
    except Exception:
        return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key"); ap.add_argument("--hf"); ap.add_argument("--B", default="2000,6000")
    ap.add_argument("--bundle"); ap.add_argument("--out"); ap.add_argument("--max_model_len", type=int, default=12288)
    ap.add_argument("--max_tokens", type=int, default=2048)
    ap.add_argument("--gpu_util", type=float, default=0.88); ap.add_argument("--extra", default="{}")
    ap.add_argument("--no_system", action="store_true"); ap.add_argument("--thinking_off", action="store_true")
    a = ap.parse_args()
    from vllm import LLM, SamplingParams
    t0 = time.time()
    llm = LLM(model=a.hf, max_model_len=a.max_model_len, gpu_memory_utilization=a.gpu_util, seed=0, **json.loads(a.extra))
    load_s, mem = time.time() - t0, gpu_mem()
    sp = SamplingParams(temperature=0, max_tokens=a.max_tokens)
    kw = {"chat_template_kwargs": {"enable_thinking": False}} if a.thinking_off else {}
    fix = (lambda m: [{"role": "user", "content": m[0]["content"] + "\n\n" + m[1]["content"]}] + m[2:]) if a.no_system else (lambda m: m)

    def gen(msgs):
        if not msgs:
            return [], 0.0
        t = time.time()
        outs = llm.chat([fix(m) for m in msgs], sp, use_tqdm=False, **kw)
        return [(o.outputs[0].text, len(o.prompt_token_ids), len(o.outputs[0].token_ids), o.outputs[0].finish_reason) for o in outs], time.time() - t

    def record(p, role, i, k, m, res):
        txt, ti, to, fin = res
        out = C.parse_json(txt)
        cek = C.verify_s2 if p["item"] == "KAT-S2" else (lambda o, ev: C.verify(p["item"], o, ev))
        err = cek(out, p["tor"] + p["ref"]) + (["TERPOTONG"] if fin == "length" else [])
        return {"doc": p["doc"], "item": p["item"], "role": role, "jendela": i, "n_jendela": k, "messages": m, "raw": txt,
                "tok_in": ti, "tok_out": to, "parsed": out, "errors": sorted(set(err))}

    docs = sorted(os.listdir(os.path.join(a.bundle, "inputs")))
    for B in [int(x) for x in a.B.split(",")]:
        od = os.path.join(a.out, f"{a.key}_B{B}")
        if os.path.exists(os.path.join(od, "summary.json")):
            print("lewati", od); continue
        os.makedirs(od, exist_ok=True)
        plans = []
        for d in docs:
            items = C.load_doc(os.path.join(a.bundle, "inputs"), d)
            plans += [C.plan(d, items[it], B) for it in C.S1 if it in items] + [C.plan_s2(d, items, B)]
        waktu = {}
        # Tahap A: penilai per jendela
        msgs = lambda p, w, i: (C.msgs_s2(p["doc"], w, p["ref"], (i, len(p["win"]))) if p["item"] == "KAT-S2"
                                else C.msgs_penilai(p["doc"], p["item"], w, p["ref"], (i, len(p["win"]))))
        spec = [(p, i, len(p["win"]), msgs(p, w, i)) for p in plans for i, w in enumerate(p["win"], 1)]
        res, waktu["A"] = gen([s[3] for s in spec])
        calls = [record(p, "penilai", i, k, m, r) for (p, i, k, m), r in zip(spec, res)]
        # Tahap C: satu kali ulang untuk jawaban gagal verifier atau terpotong
        idx = [j for j, c in enumerate(calls) if c["errors"]]
        msgsC = [calls[j]["messages"] + [{"role": "assistant", "content": calls[j]["raw"]},
                 {"role": "user", "content": TERPOTONG if "TERPOTONG" in calls[j]["errors"] else
                  (ULANG_S2.format(", ".join(calls[j]["errors"])) if calls[j]["item"] == "KAT-S2" else
                   C.retry_note(calls[j]["item"], calls[j]["parsed"], calls[j]["errors"], spec[j][0]["tor"] + spec[j][0]["ref"]))}] for j in idx]
        resC, waktu["C"] = gen(msgsC)
        akhir = {j: calls[j] for j in range(len(calls))}
        for j, m, r in zip(idx, msgsC, resC):
            rec = record(spec[j][0], "ulang_penilai", calls[j]["jendela"], calls[j]["n_jendela"], m, r)
            rec["errors_awal"] = calls[j]["errors"]; calls.append(rec)
            if len(rec["errors"]) <= len(calls[j]["errors"]):
                akhir[j] = rec
        # Gabung jendela per pertanyaan dengan operator logika
        per_q = {}
        for j, (p, i, k, m) in enumerate(spec):
            per_q.setdefault((p["doc"], p["item"]), (p, []))[1].append((akhir[j]["parsed"], akhir[j]["errors"]))
        with open(os.path.join(od, "calls.jsonl"), "w") as f:
            for r in calls:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        with open(os.path.join(od, "final.jsonl"), "w") as f:
            for (d, it), (p, hasil) in sorted(per_q.items()):
                if it == "KAT-S2":
                    per_k, kat, tanda = C.gabung_s2(hasil)
                    for k, ans in per_k.items():
                        f.write(json.dumps({"doc": d, "item": k, "status": ans["status"], "errors": [], "answer": ans, "tanda": tanda, "kategori": kat,
                                            "operator": "S2 satu call", "n_jendela": len(p["win"]), "fallback": p["fallback"], "token_tor": p["token_tor"]},
                                           ensure_ascii=False) + "\n")
                    continue
                ans, err, tanda = C.gabung(it, hasil)
                f.write(json.dumps({"doc": d, "item": it, "status": (ans or {}).get("status"), "errors": err, "answer": ans, "tanda": tanda,
                                    "operator": C.OPERATOR[it], "n_jendela": len(p["win"]), "fallback": p["fallback"], "token_tor": p["token_tor"]},
                                   ensure_ascii=False) + "\n")
        summ = {"key": a.key, "hf": a.hf, "B": B, "prompt": C.PROMPT_VERSI, "docs": len(docs), "calls": len(calls), "load_s": round(load_s, 1),
                "gpu": mem, "waktu_s": {k: round(v, 1) for k, v in waktu.items()}, "tok_in": sum(r["tok_in"] for r in calls),
                "tok_out": sum(r["tok_out"] for r in calls), "max_tok_in": max(r["tok_in"] for r in calls),
                "terpotong": sum("TERPOTONG" in r["errors"] for r in calls)}
        json.dump(summ, open(os.path.join(od, "summary.json"), "w"), indent=1)
        print(json.dumps(summ))


if __name__ == "__main__":
    main()
