#!/usr/bin/env python3
"""
prep_pad.py — Sap xep PAD-UFES-20 thanh cau truc <lop>/<anh> ma gate0.py doc duoc.

PAD-UFES-20 de anh phang trong imgs_part_1/2/3, nhan nam o cot 'diagnostic'
cua metadata.csv. Script doc metadata roi chuyen anh vao data/20_pad_ufes/<ACK|BCC|...>/

Cach dung:
    python prep_pad.py --dry-run          # xem truoc, khong dong file
    python prep_pad.py                    # chuyen (move) anh
    python prep_pad.py --copy             # giu ban goc, chep sang
    python prep_pad.py --biopsed-only     # chi giu ca da sinh thiet xac nhan
"""

import argparse
import shutil
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
PAD = ROOT / "data" / "20_pad_ufes"
IMG_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}

# ten cot co the khac nhau tuy ban phat hanh
ID_COLS = ["img_id", "image_id", "img", "image", "filename", "file_name"]
LABEL_COLS = ["diagnostic", "diagnosis", "label", "class"]
BIOPSY_COLS = ["biopsed", "biopsied", "biopsy"]


def pick(df, candidates, what):
    lower = {c.lower(): c for c in df.columns}
    for c in candidates:
        if c in lower:
            return lower[c]
    sys.exit(f"[loi] khong tim thay cot {what}. Cac cot co san: {list(df.columns)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pad-dir", default=str(PAD))
    ap.add_argument("--metadata", default=None)
    ap.add_argument("--copy", action="store_true", help="chep thay vi di chuyen")
    ap.add_argument("--biopsed-only", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    pad = Path(a.pad_dir)
    meta_p = Path(a.metadata) if a.metadata else pad / "metadata.csv"
    if not meta_p.exists():
        sys.exit(f"[loi] khong thay {meta_p}")

    df = pd.read_csv(meta_p)
    id_col = pick(df, ID_COLS, "ten anh")
    lab_col = pick(df, LABEL_COLS, "nhan")
    print(f"[info] metadata: {len(df)} dong | id='{id_col}' nhan='{lab_col}'")

    if a.biopsed_only:
        bcol = next((c for c in df.columns if c.lower() in BIOPSY_COLS), None)
        if bcol is None:
            print("[canh bao] khong co cot biopsed, bo qua --biopsed-only")
        else:
            before = len(df)
            keep = df[bcol].astype(str).str.upper().isin(["TRUE", "1", "YES", "T"])
            df = df[keep]
            print(f"[info] loc sinh thiet: {before} -> {len(df)} dong")

    # lap chi muc moi file anh dang co (bo qua thu muc lop da tao truoc do)
    index = {}
    for p in pad.rglob("*"):
        if p.suffix.lower() in IMG_EXT:
            index.setdefault(p.name, p)
            index.setdefault(p.stem, p)
    print(f"[info] tim thay {len({v for v in index.values()})} file anh trong {pad}")

    plan, missing = [], []
    for _, r in df.iterrows():
        key = str(r[id_col]).strip()
        src = index.get(key) or index.get(Path(key).stem)
        if src is None:
            missing.append(key)
            continue
        label = str(r[lab_col]).strip().upper()
        plan.append((src, pad / label / src.name))

    counts = pd.Series([d.parent.name for _, d in plan]).value_counts()
    print("\n[ke hoach]")
    print(counts.to_string())
    if missing:
        print(f"\n[canh bao] {len(missing)} dong metadata khong tim thay file anh"
              f" (vi du: {missing[:3]})")

    if a.dry_run:
        print("\n[dry-run] chua dong gi. Bo --dry-run de thuc hien.")
        return

    done = 0
    for src, dst in plan:
        if src.resolve() == dst.resolve():
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            continue
        if a.copy:
            shutil.copy2(src, dst)
        else:
            shutil.move(str(src), str(dst))
        done += 1
    print(f"\n[ok] {'chep' if a.copy else 'chuyen'} {done} anh")

    # don thu muc rong con lai
    if not a.copy:
        for d in sorted(pad.rglob("*"), reverse=True):
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()

    print("\nBuoc tiep:")
    print("  1. tao models/class_map.json anh xa ACK/BCC/... sang ten trong 31 lop")
    print("  2. python gate0.py scan")
    print("  3. python gate0.py dedupe --train_dir <thu muc train goc>")


if __name__ == "__main__":
    main()