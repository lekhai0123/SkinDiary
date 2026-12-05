"""Export a read-only human review workpaper from the latest QA question draft.

This never changes QA labels, reviewer identity, database state, or publication
status. Positive source links are suggestions; negative labels require corpus-wide
human review before they can be submitted to the evaluator.
"""
from __future__ import annotations

from datetime import date
import json
import os
from pathlib import Path
import sys

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "infra" / "review-materials"
sys.path.insert(0, str(ROOT))


def fence(text: str) -> str:
    longest = max((len(part) for part in text.split("`")), default=0)
    marker = "`" * max(3, longest + 1)
    return f"{marker}text\n{text}\n{marker}"


def main() -> None:
    load_dotenv(ROOT / ".env")
    if not os.environ.get("DATABASE_URL"):
        raise RuntimeError("DATABASE_URL is unavailable; no export was written.")
    from admin_store import AdminStore
    from qa_drafts import candidate, read

    store = AdminStore(os.environ["DATABASE_URL"])
    with store.connect() as db:
        rows = db.execute(
            "SELECT ma_phien_ban FROM bo_cau_hoi_nhap ORDER BY ngay_cap_nhat DESC LIMIT 1"
        ).fetchall()
    if not rows:
        raise RuntimeError("No question draft exists; no export was written.")
    version = rows[0]["ma_phien_ban"]
    draft = read(store, version)
    if not draft or not isinstance(draft.get("content"), dict):
        raise RuntimeError("Latest question draft is unavailable; no export was written.")
    with store.connect() as db:
        chunks, kb_hash = candidate(db, version)
    by_id = {chunk["id"]: chunk for chunk in chunks}
    content = draft["content"]
    questions = [(split, index, item) for split in ("calibration", "evaluation")
                 for index, item in enumerate(content.get(split, []), start=1)]
    lines = [
        "# Phiếu đối chiếu bộ câu hỏi truy xuất (bản nháp)",
        "",
        f"Ngày xuất: {date.today().isoformat()}",
        f"Phiên bản candidate: `{version}`",
        f"Hash candidate: `{kb_hash}`",
        f"Hash bộ câu hỏi hiện tại: `{draft['hash']}`",
        f"Trạng thái nháp: `{draft['status']}`; người tạo được lưu trong hệ thống, chưa phải reviewer.",
        "",
        "> Chỉ là phiếu làm việc để người có chuyên môn đối chiếu PDF. Các câu hỏi, nhãn expected_ids và nguồn gợi ý chưa được xác nhận y khoa. Không tải phiếu này vào evaluator và không dùng để publish trước khi reviewer sửa/duyệt trong dashboard.",
        "",
        f"Tổng số câu: {len(questions)} (calibration: {len(content.get('calibration', []))}; evaluation: {len(content.get('evaluation', []))}).",
        "",
        "## Hướng dẫn reviewer",
        "",
        "Với từng câu positive: kiểm tra PDF gốc ở đúng trang, xác nhận chunk có hỗ trợ toàn bộ câu hỏi và không làm sai điều kiện/phủ định; sửa expected_ids nếu cần. Với từng câu negative: tìm trên toàn candidate, không chỉ đoạn bên dưới; chỉ giữ expected_ids rỗng khi không có nguồn phù hợp. Ghi tên reviewer/ngày và nhận xét; sau đó cập nhật bộ câu hỏi qua dashboard để hệ thống lưu hash/audit.",
        "",
    ]

    for split, index, item in questions:
        expected = item.get("expected_ids", [])
        lines.extend([f"## {split.title()} — câu {index:02d}", "", f"Câu hỏi: {item.get('question', '')}", ""])
        if expected:
            lines.extend([f"Nhãn gợi ý (`expected_ids`): `{', '.join(expected)}`", ""])
            for identifier in expected:
                chunk = by_id.get(identifier)
                if not chunk:
                    lines.extend([f"**Không tìm thấy chunk `{identifier}` trong candidate hiện tại.**", ""])
                    continue
                title = chunk.get("title", "")
                pages = chunk.get("pages", [])
                url = chunk.get("source_url", "")
                excerpt = chunk.get("text", "")
                lines.extend([
                    f"Nguồn gợi ý: {title}; trang PDF: {', '.join(map(str, pages))}; chunk `{identifier}`.",
                    f"URL nguồn: {url}",
                    "",
                    fence(excerpt),
                    "",
                ])
        else:
            lines.extend([
                "Nhãn gợi ý: từ chối (`expected_ids=[]`). **Chưa xác nhận** — phải tìm trên toàn bộ candidate để kiểm tra câu hỏi không được tài liệu hỗ trợ.",
                "",
            ])
        lines.extend([
            "Đối chiếu PDF gốc: [ ] đạt  [ ] sửa nhãn  [ ] loại câu",
            "Đáp ứng đầy đủ câu hỏi: [ ] có  [ ] không",
            "Reviewer: ____________________    Ngày: __________",
            "Ghi chú/sửa đổi: __________________________________________________________",
            "",
            "---",
            "",
        ])

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    output = OUTPUT_DIR / f"qa-review-{version}.md"
    output.write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({
        "output": output.relative_to(ROOT).as_posix(),
        "version": version,
        "candidate_sha256": kb_hash,
        "draft_sha256": draft["hash"],
        "status": draft["status"],
        "question_count": len(questions),
        "calibration_count": len(content.get("calibration", [])),
        "evaluation_count": len(content.get("evaluation", [])),
        "database_changed": False,
        "qa_validated": False,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
