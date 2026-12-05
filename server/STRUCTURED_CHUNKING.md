# Chia lại chunk tài liệu báo cáo

Nguồn chính thức và các nội dung đã duyệt vẫn nằm trong PostgreSQL. Đây là
bản dẫn xuất để thử nghiệm truy xuất, không sửa PDF/OCR, không tự duyệt y khoa,
không bật kho production. Qdrant dùng collection riêng theo hash bản dẫn xuất.

Quy trình mới:

1. `inspect_rechunk.py` xuất snapshot đã duyệt bằng `build_candidate`, giữ hash
   nguồn, lịch sử sửa OCR và quyết định các trang đã loại/phục hồi.
2. `build_structured_candidate.py` chạy trong Conda datn, tìm kết quả Docling
   có cùng hash PDF. Dùng nhãn `section_header`, số mục, chương và tiêu đề bệnh
   để gom các khối đã duyệt. Tiêu đề liên tiếp đi cùng nội dung kế tiếp. Không
   dựa vào từ điển đáp án SCC hay sinh nội dung bằng LLM.
   Riêng sách Bộ Y tế này có thêm ngưỡng độ cao khối chữ12đơn vịPDF: tiêu đề
   bệnh thường14,33, nhãn cơ quan trong bảng8,38. Đây là quy tắc bố cục cho sách
   này, cần xem lại khi dùng sách khác, không phải ngưỡng dùng chung mọi PDF.
3. LangChain RecursiveCharacterTextSplitter chia mục dài theo tokenizer BGE-M3
   đúng revision, mục tiêu512token, overlap48token. Tính lại cả tiêu đề khi
   kiểm tra giới hạn1024token. Bảng được tách khỏi văn bản thường; các phần bảng
   kế thừa tiêu đề cột và caption trước bảng khi có. Ngữ cảnh bảng nằm trong
   metadata, không giả làm nội dung nguyên bản.
4. Mỗi chunk giữ đường dẫn chương/bệnh/mục, parent_id, trang và danh sách
   source_id với khoảng ký tự nguồn/đích. Bộ kiểm tra đối chiếu từng khoảng,
   không cho mất chữ, đổi chữ, lẫn tài liệu hay đổi trang nguồn. Một chunk có
   thể dẫn nhiều trang; đó là các trang của những đoạn nguồn góp vào chunk,
   chưa ánh xạ số trang in trên sách.
5. `index_structured_candidate.py` lập chỉ mục GPU theo batch2, kiểm tra hợp
   đồng embedding, lưu tiến độ và tiếp tục được sau gián đoạn. Chưa chuyển kho
   live khi index chưa đủ; có kiểm tra lại nguồn cuối đợt.
6. `compare_structured_candidate.py` so sánh bản cũ/mới với cùng mô hình sinh
   và prompt trên các câu hỏi công khai. Đây là kiểm tra kỹ thuật nhỏ, không
   phải bộ QA y khoa hoặc calibration độc lập.

Lệnh PowerShell trong thư mục server:

```powershell
..\.venv\Scripts\python.exe inspect_rechunk.py
python build_structured_candidate.py
..\.venv\Scripts\python.exe index_structured_candidate.py
..\.venv\Scripts\python.exe compare_structured_candidate.py
```

Artifacts ở `infra/runtime/rechunk-v1/`: source.jsonl, kb.jsonl, manifest.json
(gồm các mục cha/alias), report-config.json. Folder hiện hỗ trợ một PDF mỗi
lần build và từ chối trường hợp không xác định được đúng bản parse. Không chạy
build đè folder khi nó đang phục vụ live: artifact đổi sẽ bị kiểm tra hash từ
chối. Cần chuẩn bị folder/version khác cho quy trình admin nhiều tài liệu.

Truy xuất đưa tiêu đề vào embedding. Khi người dùng nêu đúng một tên bệnh hoặc
alias đã lấy từ nguồn, Qdrant lọc ngay trong phạm vi bệnh đó. Nếu có nhiều bệnh,
không ép một phạm vi. Có bổ sung tối đa hai sibling từ cùng mục cha của hit;
tổng tối đa6nguồn, không đưa toàn bộ sách vào prompt. Ngưỡng0.55 vẫn là ngưỡng
thử nghiệm, phải calibration lại trước production vì phân phối điểm đã đổi.

Hạn chế: nhận cấp tiêu đề PDF còn dùng quy tắc trên nhãn Docling; không bảo đảm
mọi cấu trúc đều đúng. Các tiểu mục lẫn trong một đoạn dài, bảng nhiều tầng hoặc
mục dài có thể cần xử lý thêm. Same-model support checker vẫn có thể chấp nhận
suy diễn sai. Không được coi có trích dẫn là đã kiểm định câu trả lời.

Tham khảo cấu trúc chunk và contextualized embeddings của Docling:
https://docling-project.github.io/docling/_generated/examples/hybrid_chunking/
Thực tế bản này dùng cấu trúc Docling + LangChain, không gọi HybridChunker và
không đưa nội dung Docling chưa duyệt thay thế snapshot đã duyệt.
