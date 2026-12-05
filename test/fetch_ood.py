#!/usr/bin/env python3
"""
fetch_ood.py — Tai anh far-OOD (khong phai da) vao data/30_ood_nonskin/

Nguon mac dinh: Imagenette (subset 10 lop cua ImageNet, fast.ai, ~325MB, khong can dang ky).
Loc bo anh co nhieu vung da (ImageNet co rat nhieu anh chua nguoi) truoc khi luu.

Cach dung:
    python fetch_ood.py                          # tai + loc + lay 400 anh
    python fetch_ood.py --n 800 --skin-max 0.10  # nhieu hon, loc gat hon
    python fetch_ood.py --source dir --src-dir /duong/dan/anh-co-san
    python fetch_ood.py --dry-run                # chi kiem tra, khong tai

Yeu cau: numpy, pillow  (khong can torch)
"""

import argparse
import shutil
import sys
import tarfile
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent
DEST = ROOT / "data" / "30_ood_nonskin"
CACHE = ROOT / ".cache"

IMAGENETTE_URL = "https://s3.amazonaws.com/fast-ai-imageclas/imagenette2-320.tgz"
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


# ------------------------------------------------------------------ tai ve

def _progress(done, total):
    if total <= 0:
        return
    pct = done / total * 100
    bar = "#" * int(pct / 2.5)
    sys.stdout.write(f"\r  [{bar:<40}] {pct:5.1f}%  "
                     f"{done / 1e6:.0f}/{total / 1e6:.0f} MB")
    sys.stdout.flush()


def download(url, dst):
    if dst.exists() and dst.stat().st_size > 1_000_000:
        print(f"[cache] da co {dst.name} ({dst.stat().st_size / 1e6:.0f} MB)")
        return dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".part")
    print(f"[tai] {url}")
    with urllib.request.urlopen(url) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length", 0))
        done = 0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            _progress(done, total)
    print()
    tmp.rename(dst)
    return dst


def extract(tgz, out):
    marker = out / ".done"
    if marker.exists():
        print(f"[cache] da giai nen tai {out}")
        return out
    print(f"[giai nen] {tgz.name} ...")
    out.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tgz) as t:
        # chi lay file anh, bo qua duong dan tuyet doi / vuot thu muc
        members = []
        for m in t.getmembers():
            p = Path(m.name)
            if m.isfile() and p.suffix.lower() in IMG_EXT and ".." not in p.parts \
                    and not p.is_absolute():
                members.append(m)
        t.extractall(out, members=members)
    marker.touch()
    print(f"[ok] {len(members)} file")
    return out


# -------------------------------------------------------------- loc vung da

def skin_ratio(img, max_side=256):
    """Ty le pixel giong mau da (YCrCb + RGB rule). 0 = khong co da."""
    im = img.convert("RGB")
    im.thumbnail((max_side, max_side))
    a = np.asarray(im, dtype=np.float32)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]

    y = 0.299 * r + 0.587 * g + 0.114 * b
    cr = (r - y) * 0.713 + 128
    cb = (b - y) * 0.564 + 128
    ycrcb = (cr >= 133) & (cr <= 173) & (cb >= 77) & (cb <= 127)

    mx = a.max(-1)
    mn = a.min(-1)
    rgb = ((r > 95) & (g > 40) & (b > 20) & ((mx - mn) > 15) &
           (np.abs(r - g) > 15) & (r > g) & (r > b))

    return float((ycrcb & rgb).mean())


# ------------------------------------------------------------------ chinh

def collect(src_root):
    """Gom anh theo tung lop de lay mau deu."""
    by_class = {}
    for p in sorted(src_root.rglob("*")):
        if p.suffix.lower() not in IMG_EXT:
            continue
        key = p.parent.name
        by_class.setdefault(key, []).append(p)
    return by_class


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["imagenette", "dir"], default="imagenette")
    ap.add_argument("--src-dir", default=None, help="dung voi --source dir")
    ap.add_argument("--n", type=int, default=400, help="so anh muon giu")
    ap.add_argument("--skin-max", type=float, default=0.15,
                    help="loai anh co ty le pixel da vuot nguong nay")
    ap.add_argument("--max-side", type=int, default=512,
                    help="thu nho canh dai nhat de tiet kiem dia")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--clean", action="store_true", help="xoa thu muc dich truoc")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    rng = np.random.default_rng(a.seed)

    if a.source == "imagenette":
        if a.dry_run:
            print(f"[dry-run] se tai {IMAGENETTE_URL}")
            return
        tgz = download(IMAGENETTE_URL, CACHE / "imagenette2-320.tgz")
        src = extract(tgz, CACHE / "imagenette")
    else:
        if not a.src_dir:
            sys.exit("[loi] --source dir can --src-dir")
        src = Path(a.src_dir)
        if not src.exists():
            sys.exit(f"[loi] khong thay {src}")

    by_class = collect(src)
    if not by_class:
        sys.exit(f"[loi] khong tim thay anh trong {src}")
    print(f"[info] {sum(len(v) for v in by_class.values())} anh, "
          f"{len(by_class)} lop")

    # lay mau deu tay tung lop, du du phong 3x cho khau loc
    quota = max(1, int(a.n * 3 / len(by_class)))
    pool = []
    for k, v in by_class.items():
        idx = rng.permutation(len(v))[:quota]
        pool += [v[i] for i in idx]
    rng.shuffle(pool)
    print(f"[info] lay mau {len(pool)} anh ung vien (quota {quota}/lop)")

    if a.clean and DEST.exists():
        shutil.rmtree(DEST)
    DEST.mkdir(parents=True, exist_ok=True)

    kept, skipped_skin, failed = 0, 0, 0
    ratios = []
    for p in pool:
        if kept >= a.n:
            break
        try:
            with Image.open(p) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                r = skin_ratio(im)
                ratios.append(r)
                if r > a.skin_max:
                    skipped_skin += 1
                    continue
                im.thumbnail((a.max_side, a.max_side))
                out = DEST / f"in_{p.parent.name}_{kept:04d}.jpg"
                im.save(out, quality=92)
                kept += 1
        except Exception as e:
            failed += 1
            print(f"  [bo] {p.name}: {e}")
        if kept and kept % 100 == 0:
            print(f"  giu {kept}/{a.n} ...")

    print(f"\n[ok] giu {kept} anh -> {DEST}")
    print(f"     loai vi co da (>{a.skin_max:.0%}): {skipped_skin}")
    print(f"     loi doc: {failed}")
    if ratios:
        q = np.percentile(ratios, [50, 75, 90, 99])
        print(f"     ty le da cua anh ung vien — "
              f"median {q[0]:.3f}, p75 {q[1]:.3f}, p90 {q[2]:.3f}, p99 {q[3]:.3f}")
    if kept < a.n:
        print(f"[canh bao] chua du {a.n} anh. Tang --n nguon hoac noi long --skin-max.")
    print("\nBuoc tiep: python gate0.py scan")


if __name__ == "__main__":
    main()