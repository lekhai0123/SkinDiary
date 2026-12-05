# Bản báo cáo 0.4.0-report — 11/10/2026

## Mở trên điện thoại

Nối USB, bật USB debugging và giữ kết nối khi dùng hỏi đáp. Tại `app/server`:

```powershell
./infra/start-report.ps1 -InstallPhone
```

APK: `app/build/outputs/apk/debug/app-debug.apk`. Cài đè giữ dữ liệu ứng dụng.

## Hai luồng trình bày

1. **Trang chủ → Chọn ảnh có sẵn / Chọn tệp ảnh → Dự đoán lớp từ ảnh**. EfficientNet-B0 chạy trực tiếp trên Android từ TFLite đã đối chiếu checkpoint `final_b0_kd_student_final.pth`. Kết quả có 3 lớp đề xuất và điểm softmax, hoặc từ chối khi energy thấp. Có nút hỏi thêm về lớp; câu hỏi được điền sẵn để người dùng đọc/sửa và chủ động gửi. Không gửi ảnh vào RAG.
2. **Hỏi đáp → Dùng bản báo cáo → Đồng ý dùng bản thử nghiệm**. Chọn câu gợi ý hoặc nhập câu hỏi rồi gửi. Từ 12/10, kho báo cáo dùng BGE-M3 → Qdrant → thêm tên mục nguồn → Gemma tổng hợp từng ý và chọn mã chunk → kiểm tra tự động → server ánh xạ trích dẫn có trang/nguồn. Lựa chọn kho thử nghiệm được nhớ sau lần đồng ý; đổi kho hoặc thu hồi quyền gửi văn bản sẽ tắt lựa chọn đó.

Thử: “Bệnh vảy nến có những biểu hiện nào?”. Tài liệu hiện tại: Hướng dẫn chẩn đoán và điều trị các bệnh Da liễu — Bộ Y tế 2023, 7.080 đoạn đã lập chỉ mục. Trường hợp thiếu căn cứ vẫn từ chối; kê đơn/liều thuốc vẫn bị chặn.

Trích dẫn mặc định hiển thị gọn như “[1] Bộ Y tế · tr. 241”. Bấm dòng nguồn để xem tên tài liệu/mục, năm, phiên bản đầy đủ, đoạn bằng chứng gốc và nút mở tài liệu; bấm lại để thu gọn. Bằng chứng hiện là toàn bộ chunk, chưa định vị highlight chính xác từng câu trên PDF.

Số trang hiện là thứ tự trang PDF do parser ghi nhận; chưa ánh xạ riêng sang số trang in trong sách.

## Trạng thái cần trình bày đúng

- Đây là **bản kỹ thuật thử nghiệm**, không xác nhận chẩn đoán hoặc hiệu quả lâm sàng.
- Mapping 31 lớp lấy từ `app/test/models/class_names.json`, giữ nguyên thứ tự đầu ra; input RGB/ImageNet/NCHW 224×224, output logits.
- Energy dương `logsumexp(logits)`, T=1; ngưỡng 4.24598772 từ nghiên cứu giữ 95% test_clean. Ngưỡng chọn trên tập test, chưa calibration độc lập; `userPredictionsAvailable()` vẫn false cho sàng lọc đã kiểm chứng, nhưng có luồng phân loại nghiên cứu riêng.
- Kho báo cáo có collection Qdrant riêng `bao_cao_<hash>`. Ngưỡng cosine 0.55 là thử nghiệm, chưa được lựa chọn qua QA. Không sửa con trỏ kho chính thức, không đặt `qa_validated=true`.
- Câu trả lời thử nghiệm luôn có nhãn/ghi chú chưa kiểm định. Với generation mới, khi model lỗi UI ghi “Chưa tạo được câu trả lời”; không trả nguyên chunk làm fallback. Nếu đổi flag về extractive, cơ chế cũ vẫn có nhãn “Trích nguồn trực tiếp”.
- Tên mục hiện được suy ra từ tiêu đề nguồn gần trước đó, là heuristic cần rà soát. Kiểm tra nội dung dùng cùng Gemma, không độc lập và đã có trường hợp đánh giá nhầm trong thử nghiệm; xem `../server/experiments/RESULTS-2026-10-12.md`. Thời gian hiện khoảng 35–72 giây, chưa tối ưu tốc độ.
- Gemini/Gemma không nhận ảnh; journal mã hóa và consent lưu vẫn độc lập. Câu hỏi không lưu trên server ứng dụng. API native LM Studio dùng `store=false`, `reasoning=off` cho tác vụ chọn câu; xem [tài liệu LM Studio](https://lmstudio.ai/docs/developer/rest/chat).
- BGE-M3 đang chạy GPU trong Conda `datn`, hỗ trợ batch tối đa 8 đoạn, kiểm tra số token/dimension/revision. Reranker tạm không dùng để giữ RAM cho báo cáo; `infra/start-reranker.ps1` khởi động lại nếu cần.

## Lập chỉ mục lại khi đổi nguồn

Tại `app/server`:

```powershell
../.venv/Scripts/python.exe report_rag.py --version <ma-phien-ban>
```

Lập chỉ mục tiếp từ các vector đã lưu khi bị gián đoạn. Chỉ báo ready sau khi đủ tất cả đoạn và kiểm tra lại hash. Nguồn bị thu hồi hoặc hash thay đổi sẽ ngừng phục vụ bản báo cáo. Duyệt/kiểm định/công bố chính thức vẫn dùng dashboard theo quy trình cũ.
