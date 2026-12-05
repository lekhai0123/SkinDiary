# Nhập PDF và OCR tự động — bản nháp

Chạy cục bộ: môi trường riêng CPU hoặc Conda `datn` với CUDA. Docling giữ bố cục, cấu trúc bảng và provenance trang/tọa độ. Tesseract 5.5 với `tessdata_best` vie+eng được pin revision/hash; bước Tesseract vẫn chạy CPU. Không gửi tài liệu tới dịch vụ OCR bên ngoài.

## Parser revision 10 — 21/10/2026

Giữ chữ bên trong hình/sơ đồ bằng `traverse_pictures=True`; những đoạn này cần đối chiếu quan hệ các nhánh. Cache tối đa hai pipeline theo loại trang trong một tài liệu, tự giảm xuống một khi RAM/CUDA headroom thấp và giải phóng sau tác vụ. Vẫn dùng batch OCR/layout/table 1/2/1, queue 4, tối đa 8 trang/lô.

Trang có lớp chữ đủ dài nhưng parser giữ dưới 60% số từ được gắn lỗi thiếu nội dung, kèm ảnh/chữ PDF để đối chiếu; fallback không tự đưa vào chunk. Đây là heuristic cảnh báo, không phải chứng nhận chất lượng. Profiling từng bước và thời gian batch được lưu cùng confidence/progress.

Benchmark route switching có cache giảm 22% thời gian trên cặp lượt lặp lại; không suy ra mọi PDF nhanh hơn 22%. Chi tiết và giới hạn: [PARSE-OPTIMIZATION-2026-10-12.md](../experiments/PARSE-OPTIMIZATION-2026-10-12.md). Tài liệu/KB đã lưu không tự thay đổi; dùng parser mới khi nhập hoặc phục hồi lại.

## Tiến trình và chunker revision 3 — 16/10/2026

Dashboard nhận thời gian đã chạy và ETA phần đọc trang. ETA dùng mẫu thực của tác vụ, tách route và nhóm kích thước batch; bỏ lượt khởi tạo đầu, không dùng checkpoint cache như mẫu tốc độ. Chưa đủ mẫu thì hiển thị đang hiệu chỉnh. Khoảng thời gian là heuristic, chưa gồm chia đoạn/lưu kết quả; số đo cũ quá 60 giây được đánh dấu đang cập nhật.

Chunker revision 3 định vị đoạn cuối theo đúng đuôi nguồn và kiểm tra toàn bộ phần chữ được bao phủ. Thay đổi chunker làm tính lại chunk nhưng vẫn tái sử dụng checkpoint parse còn hợp lệ. Worker giữ tác vụ ở hàng đợi nếu parser đang bận, không đánh dấu thất bại vì tranh chấp khóa.

Đã kiểm chứng cả PDF 474 trang, 8.750 đoạn thô chưa duyệt; mục lục trang 3–5 cần đối chiếu/loại khỏi KB. Báo cáo: [PARSE-PROGRESS-2026-10-16.md](../experiments/PARSE-PROGRESS-2026-10-16.md).

## Conda datn / GTX 1080 Ti

Môi trường `datn` dùng PyTorch `2.10.0+cu126` / torchvision `0.25.0+cu126`, bao gồm kiến trúc Pascal `sm_61`. Không thay bằng lock CPU hoặc CUDA mới không hỗ trợ card này. Các gói nền numpy/Pillow/timm được giữ bằng `constraints-datn-gpu.txt`; Pillow 12.3.0 còn 24 advisory record trong lần pip-audit trực tiếp ngày 22/10, trong khi Docling Core yêu cầu Pillow `<13` và advisory hiện nêu 13.0.0 là bản sửa. Không ép nâng khi parser chưa tương thích. DATN chỉ xử lý PDF và nay tắt tường minh `generate_picture_images` cùng `include_bitmap_images`, tránh giải mã các bitmap/JP2 nhúng bằng Pillow; test cấu hình converter và OCR scan fixture đạt. Đây là biện pháp giảm đường tiếp xúc đã kiểm thử, không đóng toàn bộ dependency advisory. Cài Docling bằng `setup-datn.ps1`. Bản chụp danh sách gói trước/sau cài đặt nằm trong `infra/runtime/datn-*-docling.txt`.

```powershell
.\ocr\setup-datn.ps1
.\ocr\run.ps1 -CondaEnv datn -Device cuda -Pdf path\document.pdf -Output path\draft -Metadata path\source.json
```

`DOCLING_DEVICE=cpu/cuda/auto` điều khiển accelerator; mặc định là `auto` ở parser và `ocr/run.ps1`. CUDA được chọn khi PyTorch hỗ trợ và còn ít nhất 1.5 GiB VRAM cùng 1 GiB RAM trống; nếu tài nguyên giảm xuống dưới ngưỡng giữa các lô, converter được giải phóng và phần còn lại tiếp tục trên CPU. `cuda` tường minh sẽ báo lỗi nếu thiếu headroom; `cpu` luôn chạy CPU. Policy/device tham gia cache key, và từng batch ghi accelerator đã dùng. CUDA tăng tốc layout/table, không đổi engine OCR hay tự duyệt nội dung. Tesseract CLI vẫn chạy CPU. Tác vụ đang chạy không đổi device giữa chừng; cấu hình worker `auto` chỉ có hiệu lực khi worker mới khởi động.

`infra/start-admin.ps1` đọc cấu hình local `infra/runtime/ocr-runtime.json` (`python`: đường dẫn interpreter, `device`: cpu/cuda/auto) nếu có. Worker đang sống trong môi trường cũ được giữ; đổi cấu hình chỉ áp dụng khi khởi động worker mới, không tự chuyển tác vụ đang chạy.

## Tài liệu dài và tiếp tục sau lỗi — pipeline 8

Mỗi lô tối đa 8 trang cùng tuyến OCR. Queue giữa các bước giới hạn 4; batch OCR/layout/table là 1/2/1. Giữ converter khi các lô liên tiếp cùng tuyến để không tải model lại cho từng lô; giải phóng khi đổi tuyến. GPU không loại bỏ hoàn toàn nhu cầu RAM cho đọc PDF/layout/chunking.

`parsed/parts/` lưu checkpoint sau từng lô thành công bằng atomic write; chỉ tái dùng khi hash nội dung checkpoint, PDF/metadata và cấu hình parser/model khớp. Trang/provenance gốc được giữ. Thay cấu hình/nguồn hoặc checkpoint hỏng khiến lô đó được đọc lại. Checkpoint không phải candidate được duyệt; `document.json` vẫn chỉ được ghi sau khi hoàn tất toàn bộ PDF và chia chunk.

Raw Docling export `docling.json` được ghép tuần tự từ checkpoint đã xác minh, thay vì giữ mọi bản export của các lô trong RAM đến cuối tài liệu. Báo cáo cuối, blocks và chunks hiện vẫn được dựng trong RAM trước khi ghi database; giới hạn trang/render và timeout không thay thế quota cứng bộ nhớ.

`parsed/progress.json` ghi số trang hoàn tất và bước đang chạy; API quản trị chỉ trả các trường tiến độ hợp lệ, đúng hash PDF, trong tác vụ đang xử lý. Dashboard chi tiết tự cập nhật số trang và GPU/CPU. Không dùng tiến độ hoặc checkpoint để cấp duyệt nội dung.

Admin worker chạy parser trong tiến trình con cùng môi trường OCR, với timeout mặc định 6 giờ (`ADMIN_PARSER_TIMEOUT_SECONDS`, hợp lệ 60–43.200 giây). Khi quá hạn, worker dừng tiến trình parser và các tiến trình con của nó; job chuyển sang lỗi có thể thử lại, checkpoint thành công trước đó được giữ nguyên. Timeout chỉ là giới hạn thời gian; hệ điều hành chưa áp quota cứng RAM/VRAM cho từng job.

## Chạy

Từ `app/server`:

```powershell
./ocr/setup.ps1
./ocr/run.ps1 -Pdf 'D:/TaiLieu/huong_dan.pdf' -Output './ocr/output/huong_dan' -Metadata './nguon.json'
./ocr/.env/python.exe -m pytest ocr/test_pipeline.py -q
./ocr/.env/python.exe ocr/benchmark.py
./ocr/.env/python.exe ocr/benchmark_layout.py
./ocr/.env/python.exe ocr/verify_outputs.py
./ocr/setup-paddle.ps1
./ocr/.paddle-env/Scripts/python.exe ocr/benchmark_paddle.py
```

`nguon.json` ghi tên tài liệu, đơn vị phát hành, URL chính thức, phiên bản/năm và ngày truy cập. Metadata được lưu cùng bản nháp; chưa phải bước xét duyệt hoặc xuất bản. Tokenizer BGE-M3 phải có sẵn trong `embedding/cache/hub`, đúng revision đã pin. Ví dụ cấu trúc metadata (thay bằng nguồn thật):

```json
{"tieu_de":"Tên hướng dẫn","don_vi_phat_hanh":"Đơn vị chính thức","url":"https://example.org/huong-dan.pdf","nam":2026,"phien_ban":"1","ngay_truy_cap":"2026-10-07"}
```

## Chọn OCR

- `auto` mặc định: trang có chữ gốc và không có ảnh → tắt OCR; trang không có chữ hoặc chứa ký tự lỗi → full-page OCR; trang có chữ và ảnh → PDF-aware layout-region OCR, giữ chữ gốc và xử lý vùng cần OCR.
- `off`: admin buộc giữ text gốc. Bản scan có thể không thu được nội dung.
- `force`: admin buộc OCR toàn trang khi lớp text lỗi nhưng heuristic chưa phát hiện.

Đây là heuristic bảo thủ: logo cũng có thể làm trang đi qua tuyến hybrid. Một lớp text sai nhưng vẫn là ký tự hợp lệ có thể không bị phát hiện. Không dùng một ngưỡng số ký tự để kết luận mọi trang ít chữ đều là scan. Docling xử lý các nhóm trang liên tiếp theo tuyến; không chạy OCR hai lần trên toàn tài liệu.

## Kết quả

- `document.json`: hash PDF/cấu hình, tuyến từng trang, block, chunk, số token, offset trong **text Docling đã trích xuất**, số trang/tọa độ và trạng thái cần kiểm tra.
- `docling.json`: dữ liệu cấu trúc đầy đủ, gồm bảng và provenance.
- `preview.md`: nội dung xem trước với chỉ dẫn block/trang.
- `review/`: ảnh gốc và ảnh bỏ đường kẻ của bảng mà Docling chưa đọc được. OCR phục hồi vào sidecar `issues`, giữ trang/tọa độ; **không tự đưa vào chunk** vì cấu trúc ô và số liệu chưa xác minh. Bảng rỗng là lỗi chặn, bản nháp chuyển `needs_review` thay vì âm thầm bỏ bảng rồi coi là hoàn tất.

Chunking dùng `RecursiveCharacterTextSplitter` của `langchain-text-splitters` với bộ đếm token BGE-M3, mục tiêu 384 token, overlap 48 token. Giữ ranh giới block nguồn; không ghép nội dung ở các trang khác nhau. Một block kéo dài nhiều trang giữ đủ provenance nhưng offset không thể ánh xạ riêng từng chữ về PDF. Bảng dài có thể chia đoạn và luôn cần đối chiếu cấu trúc trước khi dùng RAG. Header/footer còn có thể cần lọc ở bước biên tập.

Cache chỉ tái dùng khi PDF, metadata, engine/model và cấu hình khớp. Chỉ một tác vụ nhập/OCR chạy tại một thời điểm; tác vụ thứ hai báo bận để lớp job queue của admin thử lại. Giải phóng model khi đổi tuyến để giảm bộ nhớ. Bản nháp không tự duyệt, không ghi PostgreSQL hoặc Qdrant sản phẩm. Không dùng LLM tự sửa dấu, số, đơn vị, phủ định hay tên thuốc. OCR và bảng được đánh dấu cần kiểm tra dù kết quả có vẻ tốt. `confidence` là chỉ báo của Docling, không phải chứng nhận độ chính xác; `empty_pages_requiring_review` liệt kê trang không thu được text.

## Kiểm tra độ chính xác

`benchmark.py` tạo PDF tiếng Việt giả lập gồm chữ gốc, scan 300 DPI và trang hỗn hợp; đo CER/WER cùng số, đơn vị và từ phủ định. Đây là smoke test kỹ thuật, không phải benchmark y khoa. Để chọn engine cần thêm 20–30 trang thật, ground truth kiểm tra tay, gồm scan mờ/nghiêng, bảng, hai cột, đơn vị và phủ định; đo lỗi cấu trúc/thứ tự đọc, thời gian và bộ nhớ ngoài CER/WER.

`benchmark_layout.py` kiểm tra bảng và hai cột ở PDF native/scan. Bản native giữ bảng và thứ tự cột đúng trên fixture; bản scan vẫn có nguy cơ xen dòng giữa hai cột và mất cấu trúc bảng. Confidence OCR cao không phát hiện hết lỗi này. Không công bố tài liệu scan phức tạp khi chưa đối chiếu preview, bảng và thứ tự đọc với nguồn. Ưu tiên bản PDF có text gốc do đơn vị chính thức phát hành khi có.

Kết quả đợt triển khai OCR ban đầu: 7 test OCR đạt; 16 test backend/PostgreSQL/Qdrant đạt. Kiểm tra đầu cuối `verify_outputs.py` đạt cho tuyến xử lý, cache, provenance, JSON chuẩn, phục hồi số/đơn vị trong bảng, chặn bảng chưa duyệt và cảnh báo hiển thị trong preview. Hiện đã có [dashboard quản trị](../admin/README.md) upload/đối chiếu trang gốc/duyệt, worker PostgreSQL queue và luồng kiểm định/công bố/thu hồi. CLI vẫn dùng được cho kiểm tra độc lập; parser không tự duyệt nội dung hay công bố KB.

Đã cài và chạy PaddleOCR 3.7.0 / PaddlePaddle 3.0.0 CPU trong môi trường riêng, detector PP-OCRv5_mobile_det và recognizer latin_PP-OCRv5_mobile_rec. Cấu hình này trên mẫu scan hiện tại kém hơn Tesseract (CER 10,57% so với 2,20%), còn lỗi dấu tiếng Việt. Giữ Tesseract làm mặc định tạm thời, chưa tự động dùng Paddle làm fallback. Đây là kết quả của **cấu hình và mẫu cụ thể**, không phải kết luận về mọi model PaddleOCR hoặc mọi tài liệu. Cần corpus thật để quyết định engine cuối cùng. Không thể suy ra độ chính xác chỉ từ confidence do engine tự báo. Thời gian Paddle trong báo cáo chỉ là OCR ảnh, không so trực tiếp với toàn bộ parsing/layout/bảng của Docling.

Nguồn KB hợp lệ là tài liệu y học chính thức từ đơn vị uy tín theo yêu cầu của trường. Không lấy bài báo nghiên cứu, báo chí/blog làm nguồn KB. Người quản trị kiểm tra nguồn, bản trích xuất/chunk và trích dẫn; không đặt điều kiện bắt buộc phải có bác sĩ duyệt khi trường không yêu cầu. Chỉ công bố sau khi QA truy hồi/câu trả lời đạt và mỗi gợi ý có nguồn hỗ trợ.

Tham chiếu kỹ thuật: [Docling OCR](https://raw.githubusercontent.com/docling-project/docling/main/docs/examples/full_page_ocr.py), [Tesseract data files](https://tesseract-ocr.github.io/tessdoc/Data-Files.html), [cải thiện chất lượng ảnh](https://tesseract-ocr.github.io/tessdoc/ImproveQuality.html).

