# Reranker tùy chọn

Truy xuất BGE-M3/Qdrant 20 ứng viên, xếp lại bằng `BAAI/bge-reranker-v2-m3`, lấy tối đa **1 đoạn**. Model được ghim revision `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`, giới hạn 2048 token cho mỗi cặp câu hỏi/đoạn, điểm sigmoid logit. Không dùng ngưỡng cosine cho điểm reranker.

Trong dashboard **Phiên bản KB**, bật lựa chọn thử reranker khi kiểm định truy xuất. Cần hiệu chỉnh ngưỡng và đánh giá lại trên bộ câu hỏi tách biệt, rồi đối chiếu câu trả lời/xác nhận trước khi công bố. Cấu hình truy xuất gắn với báo cáo QA và phiên bản KB; không tự bật cho bản đang phục vụ. Nếu dịch vụ lỗi hoặc model/revision/ID/điểm trả về sai, không âm thầm dùng cosine với ngưỡng reranker.

## Chạy tại máy này

Dùng Conda `datn` đã cài CUDA, transformers, FastAPI và uvicorn; model cache tại `reranker/cache/hub` (ignored). `infra/runtime/reranker-runtime.json` chứa `enabled: true` và đường dẫn Python datn. Chạy từ thư mục server:

```powershell
./infra/start-reranker.ps1
Invoke-RestMethod http://127.0.0.1:8768/health
```

`start-project.ps1` cũng gọi launcher này nếu được bật. Dịch vụ bind localhost, nạp model offline, batch 1 trên GPU, tuần tự hóa inference, không ghi câu hỏi hay lưu tài liệu. `RERANKER_URL` của backend mặc định `http://127.0.0.1:8768`.

## Xác minh 11/10/2026

57 test backend/admin/QA/lifecycle/bundle/reranking đạt. Kiểm tra GPU thật xếp đúng đoạn về thủ đô Việt Nam trên hai đoạn tiếng Anh tổng hợp; khoảng 413 ms cho hai đoạn ngắn. Đây không phải benchmark 20 đoạn, đánh giá tiếng Việt hoặc kiểm định y khoa. Corpus Bộ Y tế vẫn chờ đối chiếu, chưa có so sánh QA dense/rerank trên corpus được duyệt, chưa công bố KB. Chưa nghiệm thu lựa chọn dashboard bằng browser.
