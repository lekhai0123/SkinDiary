# Các phụ thuộc chưa đủ căn cứ

Ngày 06/10/2026. Tiếp tục triển khai phần độc lập; không tự đoán giá trị hoặc đánh dấu đã xác thực.

| Hạng mục | Đã có | Cần bổ sung trước khi bật sử dụng thật |
|---|---|---|
| Model | Strict checkpoint load; TFLite hash/tensor và fixture parity trên điện thoại | Parity resize/preprocessing ảnh thật, mapping lớp/version; artifact hiện chưa có feature vector |
| Quality/energy/calibration | Replay nghiên cứu analyze_b.py: 6 ngưỡng ứng viên, provenance/hash source; Tier C chưa sinh | Ngưỡng đang chọn trên test_clean, chưa độc lập. Cần calibration/validation/config và test giữ riêng |
| RAG | Gemma API; bản nháp KB/PostgreSQL; Docling/OCR và BGE-M3 chunking; cổng admin nhập/đối chiếu/duyệt tài liệu, xuất candidate PostgreSQL giữ trang/đơn vị/năm/phiên bản; trích dẫn đánh số trong Android | Tài liệu y học chính thức đủ nội dung, QA retrieval/groundedness độc lập và ngưỡng, công bố/thu hồi version. Không yêu cầu bác sĩ duyệt bắt buộc khi trường không yêu cầu |
| Embedding | BGE-M3 revision pin, CPU service 1024 chiều; Qdrant + Gemma đã qua synthetic end-to-end | Bộ QA retrieval tiếng Việt theo KB thật và ngưỡng được kiểm chứng |
| Red-flag | Luồng độc lập đã dựng | Câu hỏi, quy tắc và cách diễn đạt cần kiểm duyệt chuyên môn |
| Theo dõi định lượng | Timeline/so sánh ảnh | Noise floor và phép đo sai số; chưa bật mm²/thay đổi bệnh |
| Branding | Nhật ký ấm áp đã chốt | Tên/logo cuối cùng có thể quyết định sau |
| Tài khoản/khôi phục | PostgreSQL cô lập theo token thiết bị, khóa giải mã Keystore | Chưa có login/đa thiết bị/key recovery; gỡ app hoặc mất khóa không đọc được nhật ký cũ |

Đích hôm nay là bản kỹ thuật chạy được và kiểm thử, không phải xác nhận hiệu quả y khoa. Không sửa protocol nghiên cứu hay train lại checkpoint.
