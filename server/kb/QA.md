# Kiểm định truy xuất KB

`kb_qa.py` đọc candidate xuất từ cổng admin; không sửa cờ duyệt, không công bố và không ghi vào collection Qdrant sản phẩm.

## Chuẩn bị bộ câu hỏi

Dashboard có **Tạo bộ câu hỏi gợi ý từ tài liệu** và trình sửa nguồn/câu hỏi trực tiếp. Không cần tự viết JSON hay nhập mã chunk. Gợi ý gồm hai tập nguồn khác vị trí, được lưu PostgreSQL dưới trạng thái chưa xác nhận. Người quản trị phải kiểm tra nguồn hỗ trợ và câu cần từ chối trên toàn bộ kho, bổ sung mọi nguồn đúng bị thiếu, tránh trùng ngữ nghĩa giữa hai tập. Có thể lưu và quay lại; chỉnh sửa sẽ bỏ xác nhận hiện tại. Thao tác này chưa chạy retrieval và không công bố KB. JSON dưới đây là tùy chọn nâng cao.

Tạo JSON với `schema_version: 1`, `reviewed_by` và hai mảng `calibration`, `evaluation`. Mỗi mảng cần ít nhất 10 câu có đáp án trong tài liệu và 10 câu không có đủ căn cứ để trả lời. Đây là mức tối thiểu kỹ thuật, không chứng minh độ an toàn y khoa.

Mỗi phần tử có `question` và `expected_ids`: danh sách mã chunk thực sự hỗ trợ trả lời; danh sách rỗng nghĩa là cần từ chối. Đối chiếu nhãn với PDF gốc. Ghi đầy đủ tất cả chunk có thể trả lời đúng để tránh tính nhầm chúng là kết quả sai. Không dùng câu hỏi/lối diễn đạt gần như trùng giữa hai tập; công cụ chỉ phát hiện trùng văn bản sau chuẩn hóa khoảng trắng và chữ hoa/thường, người duyệt vẫn cần kiểm tra rò rỉ ngữ nghĩa.

Không tạo đáp án y khoa hoặc nhãn “đúng” bằng suy đoán của LLM. Chỉ xây tập khi đã có tài liệu chính thức và chunk được đối chiếu.

## Chạy

Khởi động dịch vụ bằng `infra/start-project.ps1`, sau đó:

```powershell
../.venv/Scripts/python.exe kb_qa.py --candidate infra/runtime/release-candidate --suite infra/runtime/cau-hoi-qa.json --output infra/runtime/bao-cao-retrieval.json
```

Công cụ kiểm tra hash KB, model/revision BGE-M3 và nguồn trang, sau đó lập chỉ mục vào collection tạm `qa_tam_<uuid>` rồi xóa trong `finally`. Dense mode trả top-4 theo cosine chính xác. Rerank mode lấy 20 ứng viên, xếp lại bằng BGE reranker rồi trả top-1. Nếu dịch vụ dừng hẳn hoặc tiến trình bị kill, việc dọn có thể chưa xong; chỉ xóa đúng collection tạm sau khi xác minh tên.

Ngưỡng được chọn duy nhất trên calibration. Các tiêu chí cố định trước khi đọc evaluation: hit@4 ≥90%, tỷ lệ trả lời câu không có nguồn ≤5%, precision trên các đoạn trả về cho câu có nguồn ≥75%. Bộ câu hỏi nhỏ có độ bất định lớn; báo cáo không cung cấp chứng nhận lâm sàng. Exact search giúp đo chunk/embedding, chưa kiểm định cấu hình ANN sản phẩm hoặc chất lượng câu trả lời cuối cùng.

`retrieval_passed` chỉ đo khả năng lấy đúng đoạn theo nhãn bộ câu hỏi; `qa_validated` trong báo cáo vẫn false. Các chỉ số tìm đúng nguồn, chấp nhận sai và độ chính xác đoạn được đo trên tập đánh giá, dùng ngưỡng đã chọn từ tập hiệu chỉnh. Trường `hit_at_4` là tên cũ; trên giao diện nó được diễn giải là “có tìm thấy đoạn mang nhãn trong số đoạn trả về”, vì rerank hiện chỉ trả top-1. Kết quả này không xác nhận câu trả lời y khoa đúng. Báo cáo lưu hash KB, hash bộ câu hỏi và revision embedding. Dashboard có thể tạo câu trả lời có nguồn để người quản trị đối chiếu trước khi xác nhận và công bố. Không kích hoạt KB bằng cách sửa manifest thủ công.
