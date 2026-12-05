"""Run a hash-bound, read-only full-source parser validation under the worker watchdog.

The script reads source metadata from PostgreSQL but does not update the job,
write to Qdrant, or publish a knowledge-base version. Parser artifacts are
written only below infra/runtime/validation-parses/.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sys
from datetime import datetime


ROOT = Path(__file__).resolve().parents[1]
VALIDATION_ROOT = ROOT / "infra" / "runtime" / "validation-parses"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--document-id", required=True)
    parser.add_argument("--pdf", required=True, type=Path)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--expected-pages", required=True, type=int)
    parser.add_argument("--mode", choices=("auto", "off", "force"), default="auto")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument("--output-name")
    args = parser.parse_args()

    if len(args.expected_sha256) != 64 or any(c not in "0123456789abcdef" for c in args.expected_sha256.lower()):
        parser.error("--expected-sha256 must be a 64-character SHA-256 hex digest")
    pdf = args.pdf.resolve()
    if not pdf.is_file():
        parser.error("source PDF does not exist")
    if hashlib.sha256(pdf.read_bytes()).hexdigest() != args.expected_sha256.lower():
        parser.error("source PDF hash differs from the expected hash")

    sys.path.insert(0, str(ROOT))
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    os.environ["DOCLING_DEVICE"] = args.device
    os.environ["HF_HUB_OFFLINE"] = "1"

    from admin_store import AdminStore
    from admin_worker import run_parser_isolated

    job = AdminStore(os.environ["DATABASE_URL"]).job(args.document_id)
    if not job or job["trang_thai"] != "da_duyet" or job["ma_bam_pdf"] != args.expected_sha256.lower():
        parser.error("database source job is missing, changed, or not in the reviewed state")

    name = args.output_name or datetime.now().strftime("source-parse-%Y%m%d-%H%M%S")
    if not name or Path(name).name != name or name in (".", ".."):
        parser.error("--output-name must be a single safe directory name")
    output = (VALIDATION_ROOT / name).resolve()
    if VALIDATION_ROOT.resolve() not in output.parents:
        parser.error("output path escapes the validation runtime directory")
    if output.exists():
        parser.error("validation output already exists; refusing to overwrite")
    output.parent.mkdir(parents=True, exist_ok=True)

    run_parser_isolated(pdf, output, args.mode, job["thong_tin_nguon"])
    report = json.loads((output / "document.json").read_text(encoding="utf-8"))
    if report.get("sha256") != args.expected_sha256.lower():
        raise RuntimeError("parser report source hash validation failed")
    if len(report.get("pages", [])) != args.expected_pages:
        raise RuntimeError("parser report page-count validation failed")
    routes = Counter(page["route"] for page in report["pages"])
    print(json.dumps({
        "verified": True,
        "source_hash_matches": True,
        "pages": len(report["pages"]),
        "blocks": len(report["blocks"]),
        "chunks": len(report["chunks"]),
        "status": report["status"],
        "issues": len(report["issues"]),
        "empty_pages": len(report["empty_pages_requiring_review"]),
        "routes": dict(routes),
        "seconds": report["seconds"],
        "output": str(output),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
