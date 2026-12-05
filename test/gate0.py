#!/usr/bin/env python3
"""
gate0.py — Chay toan bo danh gia Gate 0 cho EffSkinNet student (EfficientNet-B0, 31 lop).

Muc tieu: do xem model tu tin sai den muc nao tren anh ngoai phan phoi train,
truoc khi bat dau phat trien app.

Cach dung:
    python gate0.py scan       # quet thu muc -> manifest.csv
    python gate0.py dedupe     # kiem tra trung anh giua cac tier (perceptual hash)
    python gate0.py corrupt    # sinh Tier C tu test_clean
    python gate0.py infer      # chay model, luu logits + feature 1280-d
    python gate0.py report     # tinh metric, ve bieu do, ghi SUMMARY.md
    python gate0.py all        # chay het theo thu tu tren

Yeu cau: torch, timm (hoac torchvision), numpy, pandas, pillow, scikit-learn, matplotlib
"""

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image, ImageOps, ImageFilter

# ---------------------------------------------------------------- cau hinh

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
MODELS = ROOT / "models"
OUT = ROOT / "outputs"

IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}

# tier -> (thu muc, nhan mac dinh neu khong co subfolder lop)
TIERS = {
    "test_clean": ("00_test_clean", None),        # ID, co nhan -> chuan tham chieu
    "self_normal": ("10_self_normal", "_normal"),  # da lanh cua ban -> near-OOD
    "self_lesion": ("11_self_lesion", "unknown"),  # ton thuong that, co the chua nhan
    "pad_ufes": ("20_pad_ufes", None),             # anh smartphone, co nhan
    "scin": ("21_scin", "unknown"),                # anh nguoi dung tu chup
    "ood_nonskin": ("30_ood_nonskin", "_nonskin"),  # far-OOD
    "corrupt": ("40_corrupt", None),               # sinh tu test_clean
}

# nguong pass/fail — chinh lai neu ban muon khat khe hon
GATES = {
    "conf_hi": 0.70,          # nguong "tu tin cao"
    "max_overconf_normal": 0.30,   # toi da 30% anh da lanh duoc doan conf > conf_hi
    "min_auroc_nonskin": 0.95,
    "min_auroc_nearood": 0.85,
    "target_sel_acc": 0.95,
    "min_coverage": 0.60,
}

IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def load_class_names():
    p = MODELS / "class_names.json"
    if not p.exists():
        sys.exit(f"[loi] thieu {p}. Tao file JSON chua list 31 ten lop dung "
                 f"thu tu output cua model.")
    data = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        # dang {"num_classes": 31, "class_names": [...]}
        names = data.get("class_names") or data.get("classes") or data.get("labels")
        if names is None:
            sys.exit(f"[loi] {p} la dict nhung khong co khoa "
                     f"'class_names'/'classes'/'labels'. Khoa dang co: {list(data)}")
        n = data.get("num_classes")
        if n is not None and n != len(names):
            print(f"[canh bao] num_classes={n} nhung list co {len(names)} ten")
    else:
        names = data
    if not isinstance(names, list) or not names:
        sys.exit(f"[loi] {p}: khong doc duoc danh sach ten lop")
    if len(set(names)) != len(names):
        print("[canh bao] co ten lop bi trung trong class_names")
    return names


# ---------------------------------------------------------------- 1. scan

def cmd_scan(args):
    """Quet data/ -> manifest.csv. Nhan lay tu ten thu muc con."""
    names = load_class_names()
    name_set = set(names)
    # models/class_map.json: {"ACK": "Actinic Keratosis", "MEL": "Melanoma", ...}
    cmap_p = MODELS / "class_map.json"
    cmap = json.loads(cmap_p.read_text(encoding="utf-8")) if cmap_p.exists() else {}
    if cmap:
        print(f"[info] ap dung class_map.json ({len(cmap)} anh xa)")
    rows, unmatched = [], set()

    for tier, (folder, default_label) in TIERS.items():
        base = DATA / folder
        if not base.exists():
            print(f"[bo qua] {base} chua ton tai")
            continue
        for p in sorted(base.rglob("*")):
            if p.suffix.lower() not in IMG_EXT:
                continue
            rel = p.relative_to(base)
            # nhan = ten thu muc con dau tien, neu khop class_names
            raw = cmap.get(rel.parts[0], rel.parts[0]) if len(rel.parts) > 1 else None
            if raw in name_set:
                label = raw
            elif len(rel.parts) > 1:
                unmatched.add(raw)
                label = default_label or "unknown"
            else:
                label = default_label or "unknown"
            rows.append({
                "path": str(p.relative_to(ROOT)),
                "tier": tier,
                "label": label,
                "severity": 0,
                "corruption": "",
            })

    if not rows:
        sys.exit("[loi] khong tim thay anh nao trong data/")

    df = pd.DataFrame(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    df.to_csv(ROOT / "manifest.csv", index=False)

    print(df.groupby(["tier", "label"]).size().to_string())
    print(f"\n[ok] {len(df)} anh -> manifest.csv")
    if unmatched:
        print("\n[canh bao] ten thu muc KHONG khop class_names.json "
              "(bi gan nhan 'unknown'):")
        for u in sorted(unmatched):
            print("   -", u)
        print("  -> sua ten thu muc, hoac dung class_map.json de anh xa.")


# ---------------------------------------------------------------- 2. dedupe

def dhash(img, size=8):
    """Perceptual hash 64-bit, khong can thu vien ngoai."""
    g = img.convert("L").resize((size + 1, size), Image.LANCZOS)
    a = np.asarray(g, dtype=np.int16)
    bits = a[:, 1:] > a[:, :-1]
    return int("".join("1" if b else "0" for b in bits.flatten()), 2)


def hamming(a, b):
    return bin(a ^ b).count("1")


def cmd_dedupe(args):
    """Canh bao neu anh o tier ngoai trung voi test_clean (hoac train_dir)."""
    df = pd.read_csv(ROOT / "manifest.csv")
    ref = df[df.tier == "test_clean"]
    ext = df[df.tier.isin(["pad_ufes", "scin", "self_lesion"])]
    if ref.empty or ext.empty:
        print("[bo qua] thieu tier de so sanh")
        return

    extra = []
    if args.train_dir:
        for p in sorted(Path(args.train_dir).rglob("*")):
            if p.suffix.lower() in IMG_EXT:
                extra.append(str(p))
        print(f"[info] doc them {len(extra)} anh train tu {args.train_dir}")

    def hashes(paths):
        out = []
        for sp in paths:
            try:
                with Image.open(sp) as im:
                    out.append((sp, dhash(ImageOps.exif_transpose(im))))
            except Exception as e:
                print(f"  [loi doc] {sp}: {e}")
        return out

    ref_h = hashes([str(ROOT / p) for p in ref.path] + extra)
    ext_h = hashes([str(ROOT / p) for p in ext.path])

    hits = []
    for ep, eh in ext_h:
        for rp, rh in ref_h:
            if hamming(eh, rh) <= args.threshold:
                hits.append({"external": ep, "matches": rp,
                             "hamming": hamming(eh, rh)})
                break

    OUT.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(hits).to_csv(OUT / "dedupe_hits.csv", index=False)
    print(f"[ok] {len(hits)}/{len(ext_h)} anh ngoai trung (hamming <= {args.threshold})"
          f" -> outputs/dedupe_hits.csv")
    if hits:
        print("[canh bao] loai nhung anh nay truoc khi bao cao ket qua external.")


# ---------------------------------------------------------------- 3. corrupt

def find_coeffs(src, dst):
    m = []
    for (x, y), (u, v) in zip(dst, src):
        m.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        m.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    A = np.array(m, dtype=np.float64)
    B = np.array(src, dtype=np.float64).reshape(8)
    return np.linalg.solve(A, B)


def c_jpeg(img, s):
    import io
    q = [90, 70, 50, 35, 22][s]
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=q)
    buf.seek(0)
    return Image.open(buf).convert("RGB")


def c_defocus(img, s):
    return img.filter(ImageFilter.GaussianBlur([0.7, 1.2, 2.0, 3.0, 4.5][s]))


def c_motion(img, s):
    k = [3, 5, 9, 13, 19][s]
    a = np.asarray(img, dtype=np.float32)
    acc = np.zeros_like(a)
    for i in range(k):
        acc += np.roll(a, i - k // 2, axis=1)
    return Image.fromarray(np.clip(acc / k, 0, 255).astype(np.uint8))


def c_dark(img, s):
    f = [0.80, 0.65, 0.50, 0.38, 0.28][s]
    a = np.asarray(img, dtype=np.float32) * f
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def c_wb(img, s):
    """Lech white balance: am vang (den soi dot) / am xanh."""
    g = [0.06, 0.12, 0.20, 0.28, 0.38][s]
    a = np.asarray(img, dtype=np.float32)
    a[..., 0] *= (1 + g)
    a[..., 2] *= (1 - g)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def c_noise(img, s):
    sd = [4, 9, 16, 26, 40][s]
    a = np.asarray(img, dtype=np.float32)
    a = a + np.random.normal(0, sd, a.shape)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def c_persp(img, s):
    w, h = img.size
    d = [0.03, 0.06, 0.10, 0.15, 0.21][s]
    dx, dy = w * d, h * d
    src = [(0, 0), (w, 0), (w, h), (0, h)]
    dst = [(dx, dy * 0.5), (w - dx * 0.4, 0), (w, h - dy), (dx * 0.3, h)]
    try:
        co = find_coeffs(src, dst)
    except np.linalg.LinAlgError:
        return img
    return img.transform((w, h), Image.PERSPECTIVE, co, Image.BICUBIC)


def c_occlude(img, s):
    """Che mot phan (ngon tay, long, bong do)."""
    w, h = img.size
    frac = [0.06, 0.12, 0.20, 0.30, 0.42][s]
    a = np.asarray(img).copy()
    bw, bh = int(w * frac), int(h * frac * 1.4)
    x = np.random.randint(0, max(1, w - bw))
    y = np.random.randint(0, max(1, h - bh))
    a[y:y + bh, x:x + bw] = np.random.randint(20, 60)
    return Image.fromarray(a)


CORRUPTIONS = {
    "jpeg": c_jpeg, "defocus": c_defocus, "motion": c_motion,
    "dark": c_dark, "whitebalance": c_wb, "noise": c_noise,
    "perspective": c_persp, "occlude": c_occlude,
}


def cmd_corrupt(args):
    """Sinh Tier C tu test_clean: 8 phep bien doi x 5 muc do."""
    np.random.seed(0)
    df = pd.read_csv(ROOT / "manifest.csv")
    src = df[df.tier == "test_clean"]
    if src.empty:
        sys.exit("[loi] chua co anh trong 00_test_clean/")
    if args.sample and len(src) > args.sample:
        src = src.sample(args.sample, random_state=0)
        print(f"[info] lay mau {args.sample} anh de giam thoi gian")

    base = DATA / TIERS["corrupt"][0]
    rows = []
    for cname, fn in CORRUPTIONS.items():
        for sev in range(5):
            for _, r in src.iterrows():
                dst = base / cname / f"s{sev + 1}" / r.label / Path(r.path).name
                dst.parent.mkdir(parents=True, exist_ok=True)
                if not dst.exists():
                    with Image.open(ROOT / r.path) as im:
                        im = ImageOps.exif_transpose(im).convert("RGB")
                        fn(im, sev).save(dst, quality=95)
                rows.append({"path": str(dst.relative_to(ROOT)), "tier": "corrupt",
                             "label": r.label, "severity": sev + 1,
                             "corruption": cname})
        print(f"  [ok] {cname}")

    df = df[df.tier != "corrupt"]
    pd.concat([df, pd.DataFrame(rows)], ignore_index=True).to_csv(
        ROOT / "manifest.csv", index=False)
    print(f"[ok] sinh {len(rows)} anh Tier C -> manifest.csv da cap nhat")


# ---------------------------------------------------------------- 4. infer

def build_model(arch, ckpt, n_classes, device):
    import torch
    if arch == "timm":
        import timm
        m = timm.create_model("efficientnet_b0", pretrained=False,
                              num_classes=n_classes)
    else:
        from torchvision.models import efficientnet_b0
        import torch.nn as nn
        m = efficientnet_b0(weights=None)
        m.classifier[1] = nn.Linear(m.classifier[1].in_features, n_classes)

    sd = torch.load(ckpt, map_location="cpu")
    for k in ("state_dict", "model", "model_state_dict"):
        if isinstance(sd, dict) and k in sd:
            sd = sd[k]
            break
    sd = {k.replace("module.", ""): v for k, v in sd.items()}
    missing, unexpected = m.load_state_dict(sd, strict=False)
    if missing or unexpected:
        print(f"[canh bao] missing={len(missing)} unexpected={len(unexpected)} keys. "
              f"Kiem tra lai arch/checkpoint truoc khi tin ket qua.")
    return m.eval().to(device)


def preprocess(path, size=224):
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB").resize(
            (size, size), Image.BILINEAR)
        a = np.asarray(im, dtype=np.float32) / 255.0
    a = (a - IMAGENET_MEAN) / IMAGENET_STD
    return a.transpose(2, 0, 1)


def cmd_infer(args):
    import torch
    names = load_class_names()
    df = pd.read_csv(ROOT / "manifest.csv")
    device = args.device or ("cuda" if torch.cuda.is_available() else "cpu")
    model = build_model(args.arch, MODELS / args.ckpt, len(names), device)

    feats_store = {}

    def hook(_m, _i, o):
        feats_store["f"] = o.detach().float().cpu().numpy()

    # penultimate: dau ra sau global pool (1280-d cho B0)
    target = getattr(model, "global_pool", None) or getattr(model, "avgpool", None)
    if target is None:
        sys.exit("[loi] khong tim thay lop global pool. Sua lai hook thu cong.")
    target.register_forward_hook(hook)

    paths = df.path.tolist()
    all_logits, all_feats = [], []
    B = args.batch
    with torch.no_grad():
        for i in range(0, len(paths), B):
            chunk = paths[i:i + B]
            x = np.stack([preprocess(ROOT / p, args.size) for p in chunk])
            x = torch.from_numpy(x).to(device)
            logits = model(x).float().cpu().numpy()
            f = feats_store["f"].reshape(len(chunk), -1)
            all_logits.append(logits)
            all_feats.append(f)
            if (i // B) % 20 == 0:
                print(f"  {i + len(chunk)}/{len(paths)}")

    OUT.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(OUT / "raw.npz",
                        logits=np.concatenate(all_logits),
                        feats=np.concatenate(all_feats),
                        paths=np.array(paths))
    print(f"[ok] luu logits {np.concatenate(all_logits).shape} "
          f"+ feats -> outputs/raw.npz")


# ---------------------------------------------------------------- 5. report

def softmax(z):
    z = z - z.max(1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(1, keepdims=True)


def energy_score(z, T=1.0):
    """Cang THAP cang giong OOD (dau da doi de cung chieu voi confidence)."""
    return T * np.log(np.exp(z / T).sum(1))


def fit_mahalanobis(feats, labels):
    """Tra ve (means, L) voi L la phep whitening. Dung Cholesky thay vi
    einsum lap qua tung lop — nhanh hon vai bac."""
    labels = np.asarray(labels)
    classes = sorted(set(labels.tolist()))
    n, d = feats.shape
    if n < 2 * d:
        print(f"  [canh bao] chi co {n} mau ID cho {d} chieu feature — "
              f"ma tran hiep phuong sai thieu hang, dang tang shrinkage.")
    means = np.stack([feats[labels == c].mean(0) for c in classes])
    centered = np.concatenate(
        [feats[labels == c] - means[i] for i, c in enumerate(classes)])
    cov = np.cov(centered, rowvar=False)
    # shrinkage theo Ledoit-Wolf don gian hoa: manh hon khi thieu mau
    lam = 0.10 if n < 2 * d else 1e-3
    cov = (1 - lam) * cov + lam * np.trace(cov) / d * np.eye(d)
    try:
        L = np.linalg.cholesky(np.linalg.inv(cov))
    except np.linalg.LinAlgError:
        w, V = np.linalg.eigh(cov)
        L = V @ np.diag(np.maximum(w, 1e-8) ** -0.5)
    return means, L


def maha_score(feats, means, L):
    """Khoang cach Mahalanobis nho nhat toi tam cac lop. Cao = giong ID."""
    W = feats @ L                     # mot phep matmul BLAS duy nhat
    M = means @ L
    d2 = ((W ** 2).sum(1)[:, None] - 2 * W @ M.T + (M ** 2).sum(1)[None, :])
    return -d2.min(1)


def auroc_fpr(id_s, ood_s):
    from sklearn.metrics import roc_auc_score
    y = np.r_[np.ones(len(id_s)), np.zeros(len(ood_s))]
    s = np.r_[id_s, ood_s]
    au = roc_auc_score(y, s)
    thr = np.percentile(id_s, 5)          # TPR = 95%
    fpr = float((ood_s >= thr).mean())
    return float(au), fpr


def ece(conf, correct, bins=15):
    edges = np.linspace(0, 1, bins + 1)
    e = 0.0
    for i in range(bins):
        m = (conf > edges[i]) & (conf <= edges[i + 1])
        if m.sum():
            e += m.mean() * abs(correct[m].mean() - conf[m].mean())
    return float(e)


def risk_coverage(conf, correct):
    order = np.argsort(-conf)
    c = correct[order]
    cov = np.arange(1, len(c) + 1) / len(c)
    acc = np.cumsum(c) / np.arange(1, len(c) + 1)
    trapz = getattr(np, "trapezoid", None) or np.trapz  # numpy 2.x doi ten
    aurc = float(trapz(1 - acc, cov))
    return cov, acc, aurc


def cmd_report(args):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    names = load_class_names()
    df = pd.read_csv(ROOT / "manifest.csv")
    d = np.load(OUT / "raw.npz", allow_pickle=True)
    logits, feats = d["logits"], d["feats"]
    df = df.set_index("path").loc[list(d["paths"])].reset_index()

    probs = softmax(logits)
    df["pred"] = [names[i] for i in probs.argmax(1)]
    df["conf"] = probs.max(1)
    df["entropy"] = -(probs * np.log(probs + 1e-12)).sum(1)
    df["energy"] = energy_score(logits)
    df["correct"] = (df.pred == df.label).astype(int)

    id_mask = (df.tier == "test_clean").values
    print(f"[report] {len(df)} anh, {id_mask.sum()} anh ID. "
          f"Dang khop Mahalanobis ...")
    means, L = fit_mahalanobis(feats[id_mask], df.label[id_mask].tolist())
    df["maha"] = maha_score(feats, means, L)
    print("[report] xong scores, dang tinh metric ...")

    df.to_csv(OUT / "per_image.csv", index=False)
    L = []
    A = L.append
    A("# Gate 0 — ket qua\n")

    # --- Tier A: da lanh -------------------------------------------------
    A("## G0-A · Model lam gi voi da lanh (Tier A)\n")
    a = df[df.label == "_normal"]
    if len(a):
        over = float((a.conf > GATES["conf_hi"]).mean())
        top = a.pred.value_counts().head(5)
        A(f"- n = {len(a)}, confidence trung binh **{a.conf.mean():.3f}** "
          f"(median {a.conf.median():.3f})")
        A(f"- ty le conf > {GATES['conf_hi']}: **{over:.1%}** "
          f"(nguong pass < {GATES['max_overconf_normal']:.0%})")
        A(f"- 5 lop bi doan nhieu nhat: " +
          ", ".join(f"{k} ({v})" for k, v in top.items()))
        A(f"- **{'PASS' if over < GATES['max_overconf_normal'] else 'FAIL'}**"
          f" — neu FAIL: bo hien thi chan doan don le, chuyen sang prediction set"
          f" + bat buoc khuyen nghi kham.\n")
    else:
        A("- (chua co anh trong 10_self_normal/)\n")

    # --- OOD -------------------------------------------------------------
    A("## G0-D / G1 · OOD detection\n")
    id_scores = {k: df.loc[id_mask, k].values for k in ("conf", "energy", "maha")}
    ood_defs = {
        "far-OOD (non-skin)": df.label == "_nonskin",
        "near-OOD (da lanh)": df.label == "_normal",
        "near-OOD (unknown)": (df.label == "unknown") & (df.tier != "test_clean"),
    }
    A("| Tap OOD | n | MSP AUROC | Energy AUROC | Mahalanobis AUROC | FPR@95TPR (best) |")
    A("|---|---|---|---|---|---|")
    ood_summary = {}
    for tag, m in ood_defs.items():
        m = m.values
        if m.sum() < 10:
            continue
        res = {k: auroc_fpr(id_scores[k], df.loc[m, k].values)
               for k in ("conf", "energy", "maha")}
        best = max(res, key=lambda k: res[k][0])
        ood_summary[tag] = res[best][0]
        A(f"| {tag} | {m.sum()} | {res['conf'][0]:.3f} | {res['energy'][0]:.3f} "
          f"| {res['maha'][0]:.3f} | {res[best][1]:.3f} ({best}) |")
    A("")
    for tag, au in ood_summary.items():
        need = (GATES["min_auroc_nonskin"] if "far" in tag
                else GATES["min_auroc_nearood"])
        A(f"- {tag}: AUROC {au:.3f} vs nguong {need:.2f} → "
          f"**{'PASS' if au >= need else 'FAIL'}**")
    A("")

    # --- calibration + selective prediction ------------------------------
    A("## G1 · Calibration & selective prediction (tren test_clean)\n")
    sub = df[id_mask]
    conf, corr = sub.conf.values, sub.correct.values
    cov, acc, aurc = risk_coverage(conf, corr)
    A(f"- Accuracy toan bo: **{corr.mean():.4f}**, ECE(15 bins): **{ece(conf, corr):.4f}**, "
      f"AURC: **{aurc:.4f}**")
    A("\n| Coverage | Selective accuracy |")
    A("|---|---|")
    for c in (1.0, 0.9, 0.8, 0.7, 0.6, 0.5):
        i = min(int(c * len(cov)) - 1, len(cov) - 1)
        A(f"| {c:.0%} | {acc[i]:.4f} |")
    ok_cov = cov[acc >= GATES["target_sel_acc"]]
    reach = float(ok_cov.max()) if len(ok_cov) else 0.0
    A(f"\n- Coverage toi da con dat selective accuracy ≥ "
      f"{GATES['target_sel_acc']:.0%}: **{reach:.1%}** "
      f"(nguong {GATES['min_coverage']:.0%}) → "
      f"**{'PASS' if reach >= GATES['min_coverage'] else 'FAIL'}**\n")

    plt.figure(figsize=(5, 3.5))
    plt.plot(cov, acc)
    plt.axhline(GATES["target_sel_acc"], ls="--", c="r", lw=1)
    plt.xlabel("Coverage"); plt.ylabel("Selective accuracy")
    plt.title("Risk–coverage"); plt.tight_layout()
    plt.savefig(OUT / "risk_coverage.png", dpi=150); plt.close()

    # --- Tier B: anh smartphone -----------------------------------------
    A("## G0-B · Anh smartphone that (Tier B)\n")
    b = df[df.tier.isin(["pad_ufes", "scin", "self_lesion"])]
    if len(b):
        A("| Nguon | n | Acc (neu co nhan) | Conf TB | %conf>0.7 |")
        A("|---|---|---|---|---|")
        for t, g in b.groupby("tier"):
            lab = g[g.label.isin(names)]
            ac = f"{lab.correct.mean():.4f}" if len(lab) else "—"
            A(f"| {t} | {len(g)} | {ac} | {g.conf.mean():.3f} "
              f"| {(g.conf > 0.7).mean():.1%} |")
        A(f"\n- So sanh voi test_clean acc {sub.correct.mean():.4f}: "
          f"muc sut nay chinh la con so do modality mismatch.\n")
    else:
        A("- (chua co du lieu)\n")

    # --- Tier C: do ben voi suy giam anh ---------------------------------
    A("## G0-C · Do ben truoc suy giam chat luong anh (Tier C)\n")
    c = df[df.tier == "corrupt"]
    if len(c):
        piv = c.pivot_table(index="corruption", columns="severity",
                            values="correct", aggfunc="mean")
        A(piv.round(4).to_markdown())
        base_acc = sub.correct.mean()
        A(f"\n- Baseline sach: {base_acc:.4f}. "
          f"Muc severity dau tien lam acc tut > 10 diem:")
        for cn, row in piv.iterrows():
            hit = [s for s in row.index if row[s] < base_acc - 0.10]
            A(f"  - {cn}: {'s' + str(min(hit)) if hit else 'khong tut qua nguong'}")
        A("\n→ dung bang nay de dat nguong cho image-quality gate cua Module 2.\n")
        plt.figure(figsize=(6, 4))
        for cn, row in piv.iterrows():
            plt.plot(row.index, row.values, marker="o", label=cn)
        plt.axhline(base_acc, ls="--", c="k", lw=1)
        plt.xlabel("Severity"); plt.ylabel("Accuracy")
        plt.legend(fontsize=7); plt.tight_layout()
        plt.savefig(OUT / "corruption_curve.png", dpi=150); plt.close()
    else:
        A("- (chua sinh Tier C)\n")

    (OUT / "SUMMARY.md").write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L))
    print(f"\n[ok] outputs/SUMMARY.md, per_image.csv, *.png")


# ---------------------------------------------------------------- cli

def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("scan")

    p = sub.add_parser("dedupe")
    p.add_argument("--threshold", type=int, default=6)
    p.add_argument("--train_dir", default=None,
                   help="thu muc anh train goc de kiem tra ro ri")

    p = sub.add_parser("corrupt")
    p.add_argument("--sample", type=int, default=300,
                   help="so anh test lay mau (0 = dung het 994)")

    for nm in ("infer", "all"):
        p = sub.add_parser(nm)
        p.add_argument("--ckpt", default="student_b0.pth")
        p.add_argument("--arch", choices=["timm", "torchvision"], default="timm")
        p.add_argument("--batch", type=int, default=32)
        p.add_argument("--size", type=int, default=224)
        p.add_argument("--device", default=None)
        if nm == "all":
            p.add_argument("--sample", type=int, default=300)
            p.add_argument("--threshold", type=int, default=6)
            p.add_argument("--train_dir", default=None)

    sub.add_parser("report")

    a = ap.parse_args()
    if a.cmd == "all":
        cmd_scan(a); cmd_dedupe(a); cmd_corrupt(a); cmd_infer(a); cmd_report(a)
    else:
        {"scan": cmd_scan, "dedupe": cmd_dedupe, "corrupt": cmd_corrupt,
         "infer": cmd_infer, "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    main()