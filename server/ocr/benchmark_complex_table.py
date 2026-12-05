"""Synthetic complex-table parse smoke; not medical content or validation."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time

SERVER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_ROOT))
os.environ["DOCLING_DEVICE"] = "auto"
from admin_worker import run_parser_command


def make_pdf(path: Path) -> None:
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Paragraph, Table, TableStyle

    font_path = Path("C:/Windows/Fonts/arial.ttf")
    pdfmetrics.registerFont(TTFont("DATNVN", str(font_path)))
    style = ParagraphStyle(
        "DATNSyntheticCell", fontName="DATNVN", fontSize=8, leading=10,
        textColor=colors.black, spaceAfter=0, spaceBefore=0,
    )
    header = ParagraphStyle("DATNSyntheticHeader", parent=style, fontSize=8, leading=10)
    rows = [
        [Paragraph("BẢNG A — DỮ LIỆU TỔNG HỢP, KHÔNG DÙNG LÂM SÀNG", header), "", "", "", ""],
        [Paragraph("Mã", header), Paragraph("Chỉ số quan sát", header), Paragraph("Giá trị", header),
         Paragraph("Đơn vị", header), Paragraph("Ghi chú", header)],
        [Paragraph("A.1", style), Paragraph("Đường kính trung bình", style), Paragraph("0,5–1,2", style),
         Paragraph("mm", style), Paragraph("Ước tính; theo dõi định kỳ", style)],
        [Paragraph("A.2", style), Paragraph("Diện tích bề mặt<br/>giá trị trung vị", style), Paragraph("12,75", style),
         Paragraph("mm²", style), Paragraph("Giá trị tổng hợp giả lập", style)],
        [Paragraph("B — NHÓM CHỈ SỐ KHÁC", header), "", "", "", ""],
        [Paragraph("B.1", style), Paragraph("Nhiệt độ tham chiếu", style), Paragraph("38", style),
         Paragraph("°C", style), Paragraph("Mốc mẫu, không phải ngưỡng y tế", style)],
        [Paragraph("B.2", style), Paragraph("Liều lượng minh họa", style), Paragraph("0,5", style),
         Paragraph("mg", style), Paragraph("Hàng có xuống dòng:<br/>phần hai", style)],
    ]
    table = Table(rows, colWidths=[42, 150, 82, 58, 165], repeatRows=1)
    table.setStyle(TableStyle([
        ("SPAN", (0, 0), (4, 0)),
        ("SPAN", (0, 4), (4, 4)),
        ("GRID", (0, 0), (-1, -1), 0.65, colors.HexColor("#304a48")),
        ("BACKGROUND", (0, 0), (-1, 1), colors.HexColor("#e8eee3")),
        ("BACKGROUND", (0, 4), (-1, 4), colors.HexColor("#e8eee3")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    page = canvas.Canvas(str(path), pagesize=(595, 842))
    page.setFont("DATNVN", 14)
    page.drawString(36, 790, "KIỂM THỬ BẢNG PHỨC TẠP — TÀI LIỆU GIẢ")
    _, height = table.wrap(523, 640)
    table.drawOn(page, 36, 740 - height)
    page.save()


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="datn-complex-table-") as folder:
        root = Path(folder)
        pdf = root / "synthetic-complex-table.pdf"
        output = root / "parse"
        make_pdf(pdf)
        started = time.perf_counter()
        run_parser_command([
            sys.executable, str(SERVER_ROOT / "ocr/parse_pdf.py"), str(pdf),
            "--output", str(output), "--mode", "off",
        ], timeout_seconds=600)
        report = json.loads((output / "document.json").read_text(encoding="utf-8"))
        table_blocks = [block for block in report["blocks"] if block.get("label") == "table"]
        table_text = "\n".join(block["text"] for block in table_blocks)
        # Docling may normalize dash glyphs and repeat merged-cell text per
        # output column. Compare the semantic text after dash normalization;
        # retain the original Markdown in the report for visual inspection.
        comparable_text = table_text.translate(str.maketrans({"—": "-", "–": "-", "−": "-"}))
        expected = ["BẢNG A", "A.1", "0,5-1,2", "A.2", "12,75", "B - NHÓM", "B.1", "38", "B.2", "mg"]
        positions = [comparable_text.find(marker) for marker in expected]
        result = {
            "type": "synthetic_complex_table_smoke_not_clinical_validation",
            "device": report["settings"]["accelerator"],
            "pages": len(report["pages"]),
            "routes": sorted({page["route"] for page in report["pages"]}),
            "table_blocks": len(table_blocks),
            "expected_markers_found": {marker: marker in comparable_text for marker in expected},
            "markers_in_order": all(position >= 0 for position in positions) and positions == sorted(positions),
            "table_markdown": table_text,
            "chunk_count": len(report["chunks"]),
            "blocking_issues": len(report["issues"]),
            "status": report["status"],
            "elapsed_seconds": round(time.perf_counter() - started, 3),
        }
        print(json.dumps(result, ensure_ascii=False))
        if not table_blocks or not all(result["expected_markers_found"].values()):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
