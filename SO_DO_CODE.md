# SkinDiary: chức năng nằm ở đâu, chạy ra sao

Bấm `Ctrl+Shift+V` để xem file này dạng đẹp. Bấm vào link để mở đúng chỗ.

## 1. Bức tranh chung

```
Điện thoại (Kotlin)
  ├─ Phân loại ảnh: chạy NGAY TRÊN MÁY (TFLite), ảnh không gửi cho trợ lý
  ├─ Nhật ký da: mã hóa trên máy ──► Backend ──► PostgreSQL (chỉ lưu bản mã)
  └─ Hỏi đáp / Thư viện ──► Backend :8765
                               ├─ Embedding BGE-M3 :8766  (câu hỏi → vector)
                               ├─ Qdrant :6333            (tìm đoạn gần nhất)
                               └─ LM Studio :1234         (Gemma viết câu trả lời)

Trang quản trị (web) ──► Admin :8767 ──► hàng đợi ──► Worker parse PDF
```

Ra ngoài Internet qua Cloudflare Tunnel: `api.ten-mien-cua-ban.example` (app), `admin.ten-mien-cua-ban.example` (quản trị).

## 2. Thư mục chính

| Thư mục | Là gì |
|---|---|
| `android/app/src/main/java/vn/datn/skindiary/` | App: `ui` màn hình, `data` gọi server, `model` chạy AI, `media` camera |
| `server/` | Backend và trang quản trị (Python, FastAPI) |
| `server/ocr/` | Đọc PDF |
| `server/embedding/`, `server/reranker/` | Hai dịch vụ model |
| `server/admin/web/` | Giao diện trang quản trị |
| `server/admin/schema.sql`, `server/kb/schema.sql` | Cấu trúc database |
| `server/infra/` | Script bật, tắt, sao lưu |

## 3. "Chức năng này nằm ở đâu?"

### Trên app

| Chức năng | File |
|---|---|
| Khung app, chuyển màn hình | [MainActivity.kt](android/app/src/main/java/vn/datn/skindiary/MainActivity.kt#L170) |
| Chụp ảnh | [CameraScreen.kt](android/app/src/main/java/vn/datn/skindiary/media/CameraScreen.kt#L31) |
| Chạy model phân loại 31 lớp | [LocalModel.kt](android/app/src/main/java/vn/datn/skindiary/model/LocalModel.kt#L30) |
| Đổi kết quả model thành top 3, ngoài phạm vi | [PhotoScores.kt](android/app/src/main/java/vn/datn/skindiary/model/PhotoScores.kt#L12) |
| Hiện kết quả phân loại | [PhotoPredictionView.kt](android/app/src/main/java/vn/datn/skindiary/ui/PhotoPredictionView.kt#L17) |
| Mã hóa nhật ký (AES-GCM) | [Journal.kt](android/app/src/main/java/vn/datn/skindiary/data/Journal.kt#L20) |
| Lưu và tải nhật ký | [Journal.kt](android/app/src/main/java/vn/datn/skindiary/data/Journal.kt#L88) |
| Xuất PDF nhật ký | [JournalPdf.kt](android/app/src/main/java/vn/datn/skindiary/data/JournalPdf.kt#L23) |
| Màn hỏi đáp | [AssistantScreens.kt](android/app/src/main/java/vn/datn/skindiary/ui/AssistantScreens.kt#L56) |
| Màn thư viện | [AssistantScreens.kt](android/app/src/main/java/vn/datn/skindiary/ui/AssistantScreens.kt#L190) |
| Gửi câu hỏi lên server | [AssistantClient.kt](android/app/src/main/java/vn/datn/skindiary/data/AssistantClient.kt#L43) |

### Trên server

| Chức năng | File |
|---|---|
| API chat chính, chặn câu cần bác sĩ | [app.py](server/app.py#L469) |
| Chat trên "bản báo cáo" | [report_rag.py](server/report_rag.py#L86) |
| Tìm đoạn liên quan | [vector_store.py](server/vector_store.py#L105), [structured_report.py](server/structured_report.py#L25) |
| Viết câu trả lời có nguồn | [grounded_generation.py](server/grounded_generation.py#L120) |
| Tạo embedding | [embedding/service.py](server/embedding/service.py#L62) |
| Thư viện | [app.py](server/app.py#L442) |
| Nhật ký (server chỉ giữ bản mã) | [journal_store.py](server/journal_store.py#L40) |
| Đăng nhập admin | [admin_app.py](server/admin_app.py#L197) |
| Tải PDF lên | [admin_app.py](server/admin_app.py#L439) |
| Hàng đợi parse | [admin_worker.py](server/admin_worker.py#L115) |
| Parse tự động (Docling + OCR) | [parse_pdf.py](server/ocr/parse_pdf.py#L488) |
| Parse nhanh (chỉ lấy chữ) | [parse_pdf.py](server/ocr/parse_pdf.py#L649) |
| Cắt đoạn (chunking) | [parse_pdf.py](server/ocr/parse_pdf.py#L396), [structured_chunking.py](server/structured_chunking.py#L23) |
| Loại hoặc sửa trang | [page_review.py](server/page_review.py#L32) |
| Duyệt nhanh cho demo | [demo_kb.py](server/demo_kb.py) |
| Quy trình đầy đủ: duyệt, đánh giá, công bố | [admin_store.py](server/admin_store.py#L80), [kb_qa.py](server/kb_qa.py), [kb_lifecycle.py](server/kb_lifecycle.py) |

## 4. Các luồng chính

### 4.1 Phân loại ảnh
1. Chụp hoặc chọn ảnh.
2. Thu về 224×224, chuẩn hóa màu.
3. Model EfficientNet-B0 (file `.tflite`, có kiểm tra hash) cho 31 điểm số.
4. Hiện 3 lớp cao nhất, hoặc báo "ngoài phạm vi".

Ảnh không gửi cho trợ lý. Người dùng chỉ có thể bấm hỏi tiếp bằng **tên lớp** dạng chữ.

### 4.2 Hỏi đáp (RAG)
1. App gửi câu hỏi (chữ).
2. Kiểm tra câu cần bác sĩ, nếu có thì chặn.
3. Đổi câu hỏi thành vector bằng BGE-M3.
4. Qdrant tìm 4 đoạn gần nhất, bỏ đoạn dưới ngưỡng 0,55, bổ sung đoạn cùng mục (tối đa 6).
5. Gemma viết một ý ngắn, ghi rõ lấy từ nguồn nào.
6. Server kiểm tra mã nguồn hợp lệ, gắn trích dẫn. Không đủ căn cứ thì từ chối.

App có hai kho: kho **đã công bố** (mặc định) và **bản báo cáo** (phải bấm đồng ý dùng). Tài liệu duyệt nhanh chỉ hỏi được ở **bản báo cáo**.

### 4.3 Nhập tài liệu
1. Admin tải PDF kèm thông tin nguồn.
2. Lưu file, tính SHA-256, xếp hàng (`cho_xu_ly`).
3. Worker chạy parser ở tiến trình riêng, có giới hạn thời gian và RAM.
4. Kết quả: các đoạn kèm số trang, trạng thái "Chờ đối chiếu" hoặc "Cần kiểm tra".
5. Rồi đi một trong hai đường:
   - **Đầy đủ:** đối chiếu → bản nháp → bộ câu hỏi đánh giá → xác nhận → công bố.
   - **Demo:** một nút, gộp đoạn theo tiêu đề → embedding → ghi vào Qdrant → hiện ở bản báo cáo và Thư viện.

### 4.4 Nhật ký da
Ảnh và ghi chú được mã hóa trên điện thoại rồi mới gửi. Server lưu bản mã, nhận diện thiết bị bằng hash của khóa truy cập.

## 5. Câu thầy hay hỏi

| Hỏi | Trả lời |
|---|---|
| Sao không để LLM trả lời luôn? | Dễ bịa. Ở đây chỉ trả lời từ đoạn tìm được và có trích dẫn. |
| Sao không stream? | Phải nhận đủ JSON để kiểm tra nguồn trước khi hiển thị. |
| Ngưỡng 0,55 lấy đâu ra? | Giá trị thử nghiệm, **chưa hiệu chỉnh** đầy đủ. |
| Có rerank không? | Có dịch vụ rerank, nhưng chat bản báo cáo đang tìm bằng vector, không rerank. |
| Duyệt một nút có an toàn không? | Không thay cho kiểm định. Chỉ để demo, quy trình đầy đủ nằm riêng. |
| Server có đọc được ảnh nhật ký không? | Không, chỉ có bản mã. |
| Kết quả phân loại có phải chẩn đoán không? | Không, đang thử nghiệm và chưa kiểm định độc lập. |
| Test ở đâu? | Các file `server/test_*.py` (đang được ẩn trong VS Code). |

## 6. Tập trả lời

Chọn một chức năng, tự mở file từ bảng mục 3, rồi nói theo luồng mục 4: **vào từ đâu → xử lý gì → ra cái gì**.
