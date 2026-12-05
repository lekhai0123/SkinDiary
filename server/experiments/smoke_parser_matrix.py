"""Exercise real Docling routes on synthetic multi-page PDF content.

This is a parser integration smoke, not a text-quality or medical QA test.
It writes fixtures/output to a temporary directory and prints aggregate data only.
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ocr"))


def build_fixture(pdf_path: Path, image_path: Path) -> None:
    image = Image.new("RGB", (1400, 700), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((30, 30, 1370, 670), outline="black", width=5)
    font = ImageFont.load_default(size=64)
    draw.text((80, 90), "SYNTHETIC OCR FIXTURE", fill="black", font=font)
    draw.text((80, 240), "Sample label: alpha 123", fill="black", font=font)
    draw.text((80, 390), "Sample label: beta 456", fill="black", font=font)
    image.save(image_path)

    pdf = canvas.Canvas(str(pdf_path), pagesize=letter)
    pdf.setFont("Helvetica", 14)
    pdf.drawString(60, 740, "Synthetic native text page")
    pdf.setFont("Helvetica", 11)
    pdf.drawString(60, 710, "A local parser integration fixture with ordinary selectable text.")
    pdf.showPage()

    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(60, 740, "Synthetic vector table page")
    left, top, cell_w, cell_h = 60, 700, 160, 36
    rows = [("Field", "Value", "Unit", "Notes")]
    rows.extend(
        (f"Field {index:02d}", f"{index * 1.25:.2f}", "mm", f"Synthetic row {index:02d}")
        for index in range(1, 13)
    )
    pdf.setFont("Helvetica", 10)
    for row_index, row in enumerate(rows):
        y = top - row_index * 28
        for column_index, value in enumerate(row):
            x = left + column_index * 125
            pdf.rect(x, y - 28, 125, 28)
            pdf.drawString(x + 6, y - 18, value)
    pdf.showPage()

    pdf.setFont("Helvetica", 14)
    pdf.drawString(60, 740, "Synthetic mixed text and image page")
    pdf.drawString(60, 710, "The embedded bitmap below is non-medical test content.")
    pdf.drawImage(str(image_path), 60, 390, width=480, height=240, preserveAspectRatio=True)
    pdf.showPage()

    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(60, 740, "Synthetic page with multiple embedded images")
    pdf.setFont("Helvetica", 11)
    pdf.drawString(60, 710, "Both bitmaps contain generated labels only.")
    pdf.drawImage(str(image_path), 50, 430, width=245, height=122, preserveAspectRatio=True)
    pdf.drawImage(str(image_path), 310, 430, width=245, height=122, preserveAspectRatio=True)
    pdf.drawImage(str(image_path), 180, 270, width=245, height=122, preserveAspectRatio=True)
    pdf.showPage()

    pdf.setPageSize((1224, 1584))  # 17 x 22 inch page: large, but below parser hard limits.
    pdf.setFont("Helvetica-Bold", 18)
    pdf.drawString(90, 1480, "Synthetic large-format native page")
    pdf.setFont("Helvetica", 13)
    for index in range(28):
        pdf.drawString(90, 1430 - index * 42, f"Generated line {index + 1:02d}: no real or medical data.")
    pdf.showPage()
    pdf.save()


def main() -> None:
    from parse_pdf import parse, preflight

    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="datn-parser-matrix-") as temp:
        folder = Path(temp)
        pdf_path = folder / "synthetic-mixed.pdf"
        build_fixture(pdf_path, folder / "synthetic-image.png")
        routes = preflight(pdf_path, "auto")
        observed_routes = [page["route"] for page in routes]
        if len(routes) != 5 or observed_routes != ["native", "native", "hybrid", "hybrid", "native"]:
            raise AssertionError(f"Unexpected route selection for synthetic fixture: {observed_routes}")

        report, cached = parse(pdf_path, folder / "parsed", mode="auto", source=None, target=256)
        if cached or len(report["pages"]) != 5 or not report["chunks"]:
            raise AssertionError("The first real parse did not produce a five-page chunked draft.")
        if any(not chunk.get("provenance") for chunk in report["chunks"]):
            raise AssertionError("At least one emitted chunk has no page provenance.")
        chunk_pages = sorted({
            source["page_no"]
            for chunk in report["chunks"]
            for source in chunk["provenance"]
        })
        table_blocks = sum(block["label"] == "table" for block in report["blocks"])
        extracted_text = " ".join(chunk["text"] for chunk in report["chunks"]).casefold()
        ocr_text_hits = sum(marker in extracted_text for marker in ("alpha 123", "beta 456"))
        if chunk_pages != [1, 2, 3, 4, 5] or table_blocks == 0:
            raise AssertionError("The mixed page, table, or image route lost page-grounded output.")
        if ocr_text_hits == 0:
            raise AssertionError("The OCR-routed embedded image did not yield either synthetic text marker.")
        if report["status"] not in {"draft", "needs_review"}:
            raise AssertionError("Parser returned an unexpected publication state.")

        result = {
            "scope": "synthetic non-medical parser smoke; not content QA",
            "routes": observed_routes,
            "accelerators": sorted({item.get("accelerator", "unknown") for item in report["confidence"]}),
            "batches": [
                {"pages": item["page_range"], "route": item["route"],
                 "accelerator": item.get("accelerator", "unknown"),
                 "fallback_reason": item.get("fallback_reason"),
                 "seconds": item.get("wall_seconds")}
                for item in report["confidence"]
            ],
            "pages": len(report["pages"]),
            "chunk_pages": chunk_pages,
            "chunks": len(report["chunks"]),
            "table_blocks": table_blocks,
            "image_blocks": sum(bool(block["inside_picture"]) for block in report["blocks"]),
            "synthetic_ocr_text_hits": ocr_text_hits,
            "issues": len(report["issues"]),
            "status": report["status"],
            "seconds": round(time.perf_counter() - started, 2),
        }
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
