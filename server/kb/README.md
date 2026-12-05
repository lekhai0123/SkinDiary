# Kho kiến thức da liễu

## Luồng hiện tại — 11/10/2026

Nguồn mới được nhập từ PDF y học chính thức qua dashboard quản trị tại `http://127.0.0.1:8767`: Docling tự chọn tuyến OCR, thư viện chia chunk, quản trị viên đối chiếu trang gốc rồi duyệt các đoạn. Có thể ghép các phiên bản tài liệu đã duyệt thành bản KB chung; mã đoạn và nguồn/trang được giữ nguyên. Chạy retrieval QA, xem đáp án evaluation, đối chiếu trích dẫn và xác nhận trước khi công bố. Thu hồi một nguồn cũng thu hồi các bản chung chứa nguồn đó.

Backend đọc con trỏ bản công bố trong PostgreSQL mỗi request, dùng collection Qdrant tương ứng. Không dùng nháp thay thế khi kho chưa được công bố. Tài liệu tổng hợp và bằng chứng kiểm thử ở [admin/README.md](../admin/README.md) và [kiểm chứng bản KB chung](../admin/VERIFICATION-BUNDLES-2026-10-11.md).

Đã tải và nhập bản PDF **Hướng dẫn chẩn đoán và điều trị các bệnh Da liễu — Bộ Y tế 2023**, 474 trang, từ tệp đính kèm của Sở Y tế Đồng Nai. [Hồ sơ nguồn](nguon-chinh-thuc/byt-da-lieu-2023.json) giữ URL, quyết định, hash và thông tin xuất xứ. Nhập tài liệu không đồng nghĩa với duyệt nội dung hoặc công bố; xem trạng thái thực tế trong dashboard.

## Bản nháp phát triển lịch sử

Đã tạo 31 mục gắn với danh sách lớp nghiên cứu `app/test/models/class_names.json`. Đây là 31 tóm tắt sơ khởi, mỗi mục một đoạn, chưa phải 31 thẻ bệnh đầy đủ hay mục tiêu khoảng 280 chunk trong đặc tả. Ánh xạ checkpoint chưa xác minh và chưa có bộ QA độc lập.

**Yêu cầu nguồn đã cập nhật:** dùng tài liệu y học chính thức của đơn vị uy tín theo yêu cầu giáo viên; tránh bài báo nghiên cứu, báo chí và blog. Bộ nháp DermNet/AAD/CDC bên dưới là dữ liệu phát triển lịch sử, chưa được coi là đáp ứng tiêu chí nguồn mới. Không bắt buộc bác sĩ duyệt nếu trường không yêu cầu; vẫn phải kiểm tra nguồn, trích xuất, thuật ngữ/chunk, trích dẫn và QA. Pipeline PDF/OCR mới ở [ocr/README.md](../ocr/README.md) dùng Docling và thư viện tự động chia chunk.

Nguồn được tham khảo trực tiếp: DermNet, AAD và CDC. Nội dung tiếng Việt là tóm tắt ngắn do AI biên soạn, không phải bản dịch toàn văn được nhà xuất bản chứng nhận. Không sao chép ảnh hoặc toàn bộ bài viết. Mỗi mục giữ URL, đơn vị xuất bản, ngày truy cập và hash nội dung. Người duyệt phải đối chiếu nguồn và chỉnh thuật ngữ/điều kiện trước khi duyệt.

## Dữ liệu và luồng

```
ban_thao/tai_lieu.json + danh_muc_lop.json
    → kb_pipeline.py (tokenizer BGE-M3 pin revision)
    → ban_thao/build/kb.jsonl + manifest + báo cáo
    → kb_store.py → PostgreSQL (bản nháp)
    → evaluate_draft_kb.py → Qdrant collection thử riêng → xóa collection
```

Luồng trên dành cho bản nháp JSON lịch sử, không phải luồng PDF quản trị hiện tại. Không upsert bản nháp vào collection sản phẩm. Các file CSV kiểm duyệt không cấp duyệt tự động.

## Chunking

- Builder lịch sử nhập JSON theo các mục: overview/symptoms/prevention/when_to_seek_care. Pipeline mới `ocr/parse_pdf.py` trích xuất PDF bằng Docling và chia bằng `langchain-text-splitters`, giữ nguồn/trang/tọa độ; chưa tự phân loại mục bệnh hay công bố vào KB.
- Gom nguyên câu trong một mục và một nguồn. Giữ text nguyên văn của **bản biên tập**, offset, chỉ số mục và hash; offset không phải vị trí trong trang web gốc.
- Mức thử ban đầu 384 token gồm tiêu đề + nội dung, overlap tối đa một câu nếu còn đủ ngân sách. Đây là cấu hình khởi đầu, chưa được chứng minh tối ưu.
- Token được đếm bằng tokenizer BGE-M3 thật, có special tokens. Đồng thời giữ text không quá 4.000 ký tự để khớp API. Câu dài quá ngân sách báo lỗi để biên tập lại, không âm thầm cắt. Service vẫn chặn trên 1.024 token.
- Không trộn bệnh/nguồn; ID thay khi tài liệu đổi để bản duyệt cũ không được mặc định áp dụng cho nội dung mới.

## PostgreSQL

Thêm năm bảng có tên/cột tiếng Việt không dấu, không đổi dữ liệu nhật ký:

| Bảng | Vai trò |
|---|---|
| `benh` | Danh mục nhãn nghiên cứu; `anh_xa_da_xac_minh=false` |
| `nguon_tham_khao` | URL và đơn vị xuất bản |
| `tai_lieu` | Nội dung biên tập có cấu trúc, hash, ngày truy cập theo phiên bản |
| `doan_kien_thuc` | Text/offset/token và trạng thái người/ngày duyệt |
| `phien_ban_kho_kien_thuc` | Embedding revision, cấu hình chunking, trạng thái QA và ngưỡng |

Import chạy trong transaction và có thể chạy lại. Không ghi đè trạng thái duyệt bằng import bản nháp. DB chặn `da_duyet=true` nếu thiếu người/ngày duyệt, chặn `da_kiem_tra=true` nếu chưa có ngưỡng dương. Các điều kiện kỹ thuật không chứng minh người duyệt có chuyên môn hoặc ngưỡng đã được đánh giá thật; cần biên bản bên ngoài.

## Lệnh chạy

Từ `app/server`:

```powershell
..\.venv\Scripts\python.exe kb/tao_ban_thao.py
$env:HF_HOME=(Join-Path (Get-Location) 'embedding/cache')
.\embedding\.venv\Scripts\python.exe kb_pipeline.py
..\.venv\Scripts\python.exe kb_store.py
..\.venv\Scripts\python.exe evaluate_draft_kb.py
$env:PYTHONPATH=(Get-Location).Path
..\.venv\Scripts\python.exe kb/tao_goi_duyet.py
$env:RUN_DATABASE_TESTS='1'
..\.venv\Scripts\python.exe -m pytest -q
```

Builder dùng tokenizer đã cache; không tải tự do revision mới. PostgreSQL, Qdrant và embedding phải chạy trước khi import/evaluate. Bộ phát triển có 14 câu truy hồi, một câu ngoài phạm vi và một câu guardrail. Evaluator chỉ đo truy hồi, không gọi Gemma; câu guardrail được kiểm tra trong API tests, không tính vào recall.

## Đường tới KB dùng thật

1. Làm rõ Nevus, Pigmented Benign Keratosis, Porokeratosis Actinic và Vascular lesion; đối chiếu mapping checkpoint.
2. Bổ sung triệu chứng, phòng ngừa và khi cần khám theo nguồn riêng. Không tạo thêm chunk chỉ để đạt số lượng; chia theo nội dung thực.
3. Quản trị viên kiểm tra tài liệu chính thức, nội dung trích xuất/thuật ngữ và trích dẫn, ghi nhận người/ngày/hash. Có thể nhờ người có chuyên môn kiểm tra khi cần; đây không phải điều kiện bác sĩ duyệt bắt buộc của trường. Gói kiểm duyệt lịch sử cần cập nhật trước khi dùng để công bố.
4. Tạo bộ validation và test giữ riêng, gồm câu không dấu, diễn đạt khác, bệnh có triệu chứng gần nhau, ngoài KB và yêu cầu bị chặn. Chọn ngưỡng trên validation; báo recall/precision/refusal trên test.
5. Viết bước xuất phiên bản đã duyệt từ PostgreSQL sang canonical KB, kiểm tra lại chunk/token/hash, index đúng version vào Qdrant và kiểm tra nguồn/câu trả lời Gemma. Chưa triển khai bước xuất công bố trong đợt này.

## Bằng chứng đợt đầu

16 backend tests đạt với PostgreSQL/Qdrant thật: kiểm tra chunk không mất chữ/offset, overlap/token budget, từ chối câu quá dài, không tự duyệt, import lặp và constraint duyệt. BGE-M3 thật đã build 31 đoạn. Kết quả development retrieval ở `ban_thao/build/ket_qua_truy_hoi.json`; 14 câu dễ/sát tài liệu không thay bộ QA độc lập hay đánh giá groundedness y khoa.
