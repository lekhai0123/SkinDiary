#!/usr/bin/env python3
"""
analyze_b.py — Doc sau ket qua Gate 0 tu outputs/per_image.csv

    python analyze_b.py

In ra:
  1. Model thieu hay thua tu tin (huong lech cua ECE)
  2. Accuracy PAD-UFES-20 tach theo tung lop + theo modality
  3. Ty le tu choi: neu dat nguong tren test_clean, bao nhieu anh PAD bi chan
"""

from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
df = pd.read_csv(ROOT / "outputs" / "per_image.csv")

# lop nao thuoc nguon ISIC (dermoscopy) — sua lai neu ban xac dinh khac
DERMOSCOPIC = {
    "Actinic keratosis", "Basal Cell Carcinoma", "Dermatofibroma",
    "Melanoma", "Nevus", "Pigmented Benign Keratosis",
    "Squamous cell carcinoma", "Vascular lesion",
}

idm = df.tier == "test_clean"
ID = df[idm]

# ---------------------------------------------------------- 1. huong lech
print("=" * 62)
print("1. HUONG LECH CALIBRATION (tren test_clean)")
print("=" * 62)
acc, mc = ID.correct.mean(), ID.conf.mean()
print(f"  accuracy   {acc:.4f}")
print(f"  confidence {mc:.4f}   (chenh {mc - acc:+.4f})")
print(f"  -> model {'THUA' if mc > acc else 'THIEU'} tu tin. "
      f"{'Can T > 1 de lam mem.' if mc > acc else 'Temperature scaling voi T < 1.'}")
print(f"  conf khi dung {ID[ID.correct == 1].conf.mean():.4f} | "
      f"khi sai {ID[ID.correct == 0].conf.mean():.4f}  "
      f"(chenh cang lon, abstention cang de)")

# ---------------------------------------------------------- 2. PAD per-class
pad = df[df.tier == "pad_ufes"].copy()
if len(pad):
    print("\n" + "=" * 62)
    print("2. PAD-UFES-20 THEO LOP")
    print("=" * 62)
    lab = pad[pad.label != "unknown"].copy()
    lab["modality"] = np.where(lab.label.isin(DERMOSCOPIC),
                               "dermoscopic", "clinical")
    t = lab.groupby(["modality", "label"]).agg(
        n=("correct", "size"), acc=("correct", "mean"),
        conf=("conf", "mean"), hi=("conf", lambda s: (s > 0.7).mean()))
    print(t.round(4).to_string())
    print("\n  Gop theo modality:")
    g = lab.groupby("modality").agg(n=("correct", "size"),
                                    acc=("correct", "mean"),
                                    conf=("conf", "mean"))
    print(g.round(4).to_string())
    if len(g) == 2:
        gap = g.loc["clinical", "acc"] - g.loc["dermoscopic", "acc"]
        print(f"\n  => Chenh lech clinical - dermoscopic: {gap:+.4f}")
        print("     Day la con so do truc tiep modality mismatch.")

    print("\n  Lop model hay doan nhat tren PAD (top 8):")
    print(pad.pred.value_counts().head(8).to_string())

# ---------------------------------------------------------- 3. ty le tu choi
print("\n" + "=" * 62)
print("3. TY LE TU CHOI (nguong dat tren test_clean)")
print("=" * 62)
print(f"{'score':>8} {'TPR muc tieu':>13} {'nguong':>10} "
      f"{'giu lai ID':>11} {'chan PAD':>10} {'chan non-skin':>14}")
for score in ("conf", "energy"):
    for tpr in (0.95, 0.90, 0.80):
        thr = np.percentile(ID[score], (1 - tpr) * 100)
        keep_id = float((ID[score] >= thr).mean())
        blk_pad = float((pad[score] < thr).mean()) if len(pad) else np.nan
        ns = df[df.label == "_nonskin"]
        blk_ns = float((ns[score] < thr).mean()) if len(ns) else np.nan
        print(f"{score:>8} {tpr:>13.0%} {thr:>10.3f} {keep_id:>11.1%} "
              f"{blk_pad:>10.1%} {blk_ns:>14.1%}")

if len(pad):
    print("\n  Accuracy PAD tren phan KHONG bi chan (score = conf):")
    for tpr in (0.95, 0.90, 0.80):
        thr = np.percentile(ID.conf, (1 - tpr) * 100)
        kept = pad[(pad.conf >= thr) & (pad.label != "unknown")]
        if len(kept):
            print(f"    TPR {tpr:.0%} -> con {len(kept):5d}/{len(pad)} anh, "
                  f"acc {kept.correct.mean():.4f}")