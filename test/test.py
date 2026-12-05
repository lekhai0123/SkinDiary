#!/usr/bin/env python3
"""
loadtest.py — Mo phong nguoi dung dong thoi, do TTFT va throughput cua LLM server.

Chay TRUC TIEP, khong can locust:
    python loadtest.py --url http://localhost:8080/v1/chat/completions \
                       --users 8 --duration 120

Quet nhieu muc tai de tim diem gay:
    python loadtest.py --sweep 1,2,4,8,16,32 --duration 60

Do gi:
  TTFT  — thoi gian den token dau tien (quyet dinh cam giac "muot")
  TPOT  — thoi gian trung binh moi token sau do
  E2E   — tong thoi gian mot request
  Ket qua ghi ra outputs/loadtest_*.csv de ve bieu do trong bao cao.

LUU Y: chay tren MAY KHAC voi server, neu khong CPU cua may sinh tai
se tranh tai nguyen voi server va lam sai so do.
"""

import argparse
import json
import random
import statistics as st
import threading
import time
from pathlib import Path

import requests

OUT = Path(__file__).resolve().parent / "outputs"

# cau hoi mau — thay bang cau hoi that cua app de context sat thuc te
PROMPTS = [
    "Vẩy nến có lây không?",
    "Dấu hiệu nào của nốt ruồi cần đi khám ngay?",
    "Bệnh chàm và viêm da tiếp xúc khác nhau thế nào?",
    "Kết quả AI nói tôi có thể bị dày sừng ánh sáng, nghĩa là gì?",
    "Làm sao phòng ngừa ung thư da khi đi nắng nhiều?",
    "Nấm da thân điều trị bao lâu thì khỏi?",
    "Tôi nên chụp ảnh tổn thương da thế nào cho rõ?",
    "Bệnh zona có nguy hiểm không?",
]

SYSTEM = ("Bạn là trợ lý y khoa. Chỉ trả lời dựa trên tài liệu được cung cấp, "
          "luôn kèm nguồn, và luôn khuyên người dùng đi khám bác sĩ.")

# gia lap context RAG: 3-5 chunk lay tu knowledge base
FAKE_CTX = "Tài liệu tham khảo:\n" + ("- " + "nội dung thẻ bệnh mẫu. " * 40 + "\n") * 4

results, lock = [], threading.Lock()
stop_flag = threading.Event()


def one_request(url, model, max_tokens, timeout):
    q = random.choice(PROMPTS)
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": FAKE_CTX + "\n\nCâu hỏi: " + q},
        ],
        "max_tokens": max_tokens,
        "temperature": 0.3,
        "stream": True,
    }
    t0 = time.perf_counter()
    ttft, ntok = None, 0
    try:
        r = requests.post(url, json=payload, stream=True, timeout=timeout)
        if r.status_code != 200:
            return {"ok": 0, "err": f"HTTP {r.status_code}"}
        for line in r.iter_lines():
            if not line:
                continue
            s = line.decode("utf-8", "ignore")
            if not s.startswith("data:"):
                continue
            s = s[5:].strip()
            if s == "[DONE]":
                break
            try:
                delta = json.loads(s)["choices"][0].get("delta", {})
            except Exception:
                continue
            if delta.get("content"):
                if ttft is None:
                    ttft = time.perf_counter() - t0
                ntok += 1
        e2e = time.perf_counter() - t0
        if ttft is None:
            return {"ok": 0, "err": "khong co token"}
        tpot = (e2e - ttft) / max(ntok - 1, 1)
        return {"ok": 1, "ttft": ttft, "e2e": e2e, "ntok": ntok,
                "tpot": tpot, "tps": ntok / e2e}
    except Exception as e:
        return {"ok": 0, "err": type(e).__name__}


def worker(args):
    while not stop_flag.is_set():
        r = one_request(args.url, args.model, args.max_tokens, args.timeout)
        with lock:
            results.append(r)
        # thoi gian "suy nghi" cua nguoi dung giua hai cau hoi
        t = random.uniform(*args.think)
        for _ in range(int(t * 10)):
            if stop_flag.is_set():
                return
            time.sleep(0.1)


def pct(xs, p):
    if not xs:
        return float("nan")
    xs = sorted(xs)
    return xs[min(int(len(xs) * p / 100), len(xs) - 1)]


def warmup(args):
    """Request dau tien phai nap model vao VRAM (20-40s). Chay truoc de
    khong tinh thoi gian do vao TTFT."""
    print("  [warmup] dang nap model ...", end="", flush=True)
    t = time.perf_counter()
    r = one_request(args.url, args.model, 16, max(args.timeout, 300))
    dt = time.perf_counter() - t
    if r["ok"]:
        print(f" xong sau {dt:.1f}s (TTFT {r['ttft']:.1f}s)")
        if r["ttft"] > 5:
            print("  [luu y] TTFT warmup cao — do nap model, khong tinh vao ket qua")
    else:
        print(f" THAT BAI: {r.get('err')}")
        print("  -> kiem tra server va ten model truoc khi do tai")
    return r["ok"]


def run(args, users):
    global results
    results, threads = [], []
    stop_flag.clear()
    t0 = time.time()
    for _ in range(users):
        th = threading.Thread(target=worker, args=(args,), daemon=True)
        th.start()
        threads.append(th)
        time.sleep(args.rampup / max(users, 1))
    time.sleep(args.duration)
    stop_flag.set()
    for th in threads:
        th.join(timeout=args.timeout + 5)
    dur = time.time() - t0

    ok = [r for r in results if r["ok"]]
    bad = [r for r in results if not r["ok"]]
    if not ok:
        print(f"  [{users:>3} user] TAT CA THAT BAI ({len(bad)}) "
              f"vi du: {bad[0].get('err') if bad else '?'}")
        return {"users": users, "n": 0, "err_rate": 1.0}

    ttfts = [r["ttft"] for r in ok]
    row = {
        "users": users,
        "n": len(ok),
        "err_rate": len(bad) / max(len(results), 1),
        "rps": len(ok) / dur,
        "ttft_p50": pct(ttfts, 50), "ttft_p95": pct(ttfts, 95),
        "ttft_max": max(ttfts),
        "e2e_p50": pct([r["e2e"] for r in ok], 50),
        "e2e_p95": pct([r["e2e"] for r in ok], 95),
        "tok_s_per_user": st.mean([1 / r["tpot"] for r in ok]),
        "tok_s_total": sum(r["ntok"] for r in ok) / dur,
    }
    verdict = ("GAY" if row["err_rate"] > 0.05 else
               "OK" if row["ttft_p95"] < 1.5 else
               "CHAM" if row["ttft_p95"] < 3.0 else "GAY")
    print(f"  [{users:>3} user] TTFT p50 {row['ttft_p50']:.2f}s "
          f"p95 {row['ttft_p95']:.2f}s | E2E p95 {row['e2e_p95']:.1f}s "
          f"| {row['tok_s_total']:.0f} tok/s tong "
          f"| {row['rps']:.2f} req/s | loi {row['err_rate']:.0%}  -> {verdict}")
    if len(ok) < 10:
        print(f"       [luu y] chi {len(ok)} mau — p95 chua dang tin, "
              f"tang --duration hoac giam --think")
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8080/v1/chat/completions")
    ap.add_argument("--model", default="local")
    ap.add_argument("--users", type=int, default=8)
    ap.add_argument("--sweep", default=None,
                    help="vd 1,2,4,8,16,32 — chay lan luot tung muc tai")
    ap.add_argument("--duration", type=int, default=90)
    ap.add_argument("--rampup", type=float, default=3.0)
    ap.add_argument("--max-tokens", type=int, default=256)
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--think", type=float, nargs=2, default=(3.0, 12.0),
                    help="khoang nghi giua 2 cau hoi cua mot nguoi dung (giay)")
    ap.add_argument("--no-warmup", action="store_true",
                    help="bo qua warmup (khong khuyen khich)")
    a = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    levels = ([int(x) for x in a.sweep.split(",")] if a.sweep else [a.users])
    print(f"Server: {a.url}\nMoi muc chay {a.duration}s, "
          f"think time {a.think[0]}-{a.think[1]}s\n")

    rows = []
    if not a.no_warmup:
        if not warmup(a):
            return
        time.sleep(2)
    for u in levels:
        rows.append(run(a, u))
        if len(levels) > 1:
            time.sleep(5)   # cho server nguoi giua cac muc

    import csv
    p = OUT / "loadtest.csv"
    keys = sorted({k for r in rows for k in r})
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    print(f"\n[ok] {p}")

    good = [r for r in rows if r.get("ttft_p95", 9e9) < 1.5
            and r.get("n") and r.get("err_rate", 1) <= 0.05]
    if good:
        best = max(good, key=lambda r: r["users"])
        rps = best["rps"]
        print(f"\nDiem gay: chiu duoc **{best['users']} nguoi dong thoi** "
              f"voi TTFT p95 < 1.5s ({rps:.2f} req/s)")
        for msgs in (2, 3, 5):
            dau = rps * 3600 * 12 / (msgs * 3.5)   # 3.5x he so cao diem
            print(f"  ~ {dau:,.0f} DAU neu moi nguoi hoi {msgs} cau/ngay")
    else:
        print("\nKhong muc nao dat TTFT p95 < 1.5s — giam context, "
              "bat prefix cache, hoac dung model nho hon.")


if __name__ == "__main__":
    main()