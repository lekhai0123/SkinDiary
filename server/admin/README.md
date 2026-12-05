# Quản trị tài liệu cục bộ

Cổng quản trị tại **http://127.0.0.1:8767**, tài khoản đầu tiên tạo một lần; thông tin đăng nhập nằm trong `server/infra/runtime/admin-access.txt` (ignored), không in mật khẩu ra log. `infra/start-admin.ps1` chạy web và worker ẩn, `infra/start-project.ps1` gọi cùng hạ tầng hiện có. Chỉ bind localhost, chưa triển khai cổng internet.

## Luồng sử dụng

1. Đăng nhập → **Nhập PDF mới**. Nhập tên, đơn vị phát hành, URL chính thức, năm/phiên bản và ngày truy cập. PDF tối đa 30 MiB; toàn bộ request multipart tối đa 32 MiB và bị giới hạn trước khi framework tạo file spool tạm. Mặc định OCR tự động.
2. PostgreSQL lưu hàng đợi; worker dùng môi trường Docling riêng. Có trạng thái chờ, đang trích xuất, chờ đối chiếu, cần kiểm tra và lỗi. Có thể quay lại hoặc xử lý lại khi lỗi; restart worker đưa tác vụ gián đoạn về hàng đợi.
4. Mở tài liệu: xem ảnh từng trang PDF gốc cạnh danh sách phân trang/tìm kiếm. Chọn tất cả đoạn hoặc bỏ chọn đoạn không muốn dùng, gồm cả tiêu đề và đoạn ngắn. Không cần gán bệnh hoặc mục kiến thức cho từng chunk. Gán bệnh chỉ thuộc luồng biên soạn thư viện, API cũ vẫn tương thích.
5. Mở **Chất lượng trích xuất** để xem tổng số trang chữ gốc, OCR/kết hợp và trang chưa xử lý. Chọn nhóm cần chú ý; danh sách phân trang 20 trang/lượt. Với trang thiếu chữ/lỗi bảng, có thể **Loại** kèm lý do, **Nhập bổ sung** theo PDF hoặc **Trích lại trang** bằng chế độ tự động/chữ gốc/OCR toàn trang. Loại có hoàn tác; nguồn PDF và report gốc được giữ.
5. Nhập bổ sung được worker Conda `datn` chia chunk bằng tokenizer BGE-M3 và thuật toán hiện có. Trích lại chỉ chạy một trang PDF. Cả hai đều cần xem trước cạnh PDF rồi chấp nhận; thất bại không ghi đè nội dung cũ. Sơ đồ/bảng phải đối chiếu nhánh, thứ tự đọc và đơn vị. Không thể xác minh thì loại và ghi lý do. Lựa chọn chunk lưu trên PostgreSQL, refresh không mất.
5. Xác nhận ở cấp tài liệu ghi người/ngày/hash, offset, provenance và phạm vi kiểm tra vào PostgreSQL trong cùng transaction. Không tuyên bố đã thẩm định y khoa riêng từng chunk. Một tác vụ chỉ xử lý một lần; stale hash bị từ chối. **Bản nháp không đồng nghĩa công bố**: phiên bản vẫn `da_kiem_tra=false`, ngưỡng null. Sang Phiên bản KB để chạy QA: embedding và index Qdrant cho candidate trong collection kiểm định, hiệu chỉnh ngưỡng, kiểm tra câu trả lời/trích dẫn rồi công bố. Hiện chưa tự embedding ngay sau parse.

CLI xuất cùng phiên bản:

```powershell
../.venv/Scripts/python.exe kb_release.py pdf-MA_PHIEN_BAN --output infra/runtime/release-candidate
```

Nguồn bài nghiên cứu/báo chí/blog không đáp ứng tiêu chí của trường. Quản trị viên chịu trách nhiệm đối chiếu tính chính thức của nguồn, không chỉ dựa tên đơn vị đã nhập. Không đặt yêu cầu bác sĩ duyệt bắt buộc. Công cụ `kb_qa.py` hỗ trợ đo retrieval và chọn ngưỡng trên hai tập tách biệt; xem [quy trình QA](../kb/QA.md). Chưa có corpus/bộ câu hỏi y khoa thật đã đối chiếu; không bật kho kiến thức bằng cách sửa cờ thủ công.

## Phiên bản KB: kiểm định, công bố và thu hồi

Trong màn hình tài liệu, **Chọn tất cả đoạn** áp dụng trên toàn PDF, kể cả các trang danh sách khác; **Bỏ chọn tất cả** làm ngược lại. Theo yêu cầu người dùng, chọn cả tiêu đề, đầu/chân trang và đoạn ngắn, không tự lọc theo nhãn hoặc mốc 10 ký tự. Trang đã chủ động loại hoặc nội dung gốc đã thay bằng bản phục hồi không được chọn lại. Nội dung rỗng, thiếu nguồn hoặc vượt giới hạn kỹ thuật vẫn không hợp lệ.

Bộ lọc **Đoạn ngắn · ≤20 ký tự** trong phần chất lượng giúp tìm nhanh các đoạn ngắn và những trang tập trung nhiều đoạn như vậy. Đây chỉ là gợi ý rà soát vì tiêu đề/nhãn ngắn có thể đúng; bộ lọc không tự bỏ chọn hoặc loại nội dung, và **Chọn tất cả đoạn** vẫn áp dụng cho toàn bộ đoạn hợp lệ trên tài liệu.

Mỗi đoạn có **Sửa lỗi trích xuất**: nhập chữ đúng theo PDF, ghi lý do và bấm **Lưu bản sửa**. Bản sửa lưu PostgreSQL theo hash report/index, giữ parser text và trang nguồn; có khôi phục chữ gốc. Token được đếm bởi dịch vụ BGE-M3 đúng revision, không ước lượng theo ký tự. Bản sửa cũ không tự áp dụng sau lần parse có hash khác. Chỉ sửa trước khi tạo candidate; phiên bản đã tạo được giữ bất biến.

Sau khi xử lý các cảnh báo, chọn các đoạn cần dùng và mở **Tạo bản nháp** tại thanh dưới. Hộp thoại tóm tắt trang loại/phục hồi và số đoạn; xác nhận hai checkbox, ghi nhận kiểm tra. Bản nháp chưa được embedding/công bố chỉ nhờ thao tác đó. Nếu còn trang thiếu/lỗi, nút **Xử lý các vấn đề** dẫn tới trang cần giải quyết. Quyết định loại/phục hồi do người quản trị nhập được giữ trong PostgreSQL; không có quyết định y khoa tự động.

Mở **Phiên bản KB** sau khi duyệt tài liệu:

1. Chọn phiên bản → **Tạo bộ câu hỏi gợi ý từ tài liệu**. Gemma/LM Studio đề xuất 40 câu thuộc hai tập hiệu chỉnh và đánh giá độc lập, dựa trên 20 vị trí nguồn khác nhau. Câu có nguồn và câu cần từ chối đều là gợi ý chưa được duyệt. Trình sửa hiển thị 5 câu/lượt, văn bản nguồn/trang ngay dưới câu, có tìm/thêm/bỏ nguồn, sửa, thêm/xóa câu và lưu PostgreSQL. Đối chiếu nguồn, kiểm tra câu thiếu căn cứ trên toàn kho và tránh gần trùng giữa hai tập, rồi xác nhận để chạy. Tài khoản đối chiếu tự điền từ phiên đăng nhập. JSON và cấu hình reranker trong **Tùy chọn nâng cao**. Có thể tự soạn nếu tài liệu chưa đủ vị trí nguồn để gợi ý.
2. Dashboard tự chạy kiểm định trên collection tạm, không nhận báo cáo pass do client tự khai. Giới hạn 200 câu/256 KB, mỗi tập tối thiểu 10 câu có nguồn và 10 câu cần từ chối. Một tác vụ tạo câu hỏi/kiểm định/lập chỉ mục chạy tại một thời điểm. Tạo gợi ý lưu trạng thái và giữ bộ cũ khi thất bại; restart chuyển tác vụ đang tạo sang lỗi có thể thử lại, chưa có worker tự tiếp tục generation. Kiểm định vẫn chưa có hàng đợi bền vững; không restart server khi đang chạy.
3. Nếu truy xuất đạt, chọn **Tạo câu trả lời để đối chiếu**. Hệ thống dùng cùng API/quote guardrail như Android, với collection candidate riêng, cho toàn bộ tập evaluation. Xem câu trả lời, trang nguồn và hành vi từ chối. LM Studio lỗi có thể trả `fallback` là trích nguyên văn nguồn; cần đọc trạng thái này, không coi fallback là bằng chứng model hoạt động.
4. Xác nhận nguồn/nhãn câu hỏi và câu trả lời/trích dẫn, ghi câu/trang/lỗi đã kiểm tra (ít nhất 30 ký tự). Server chặn nếu thiếu preview, preview không khớp report, trả lời câu không có nguồn hoặc trích sai mã chunk đã gắn nhãn. Đây là xác nhận của quản trị viên, không phải đánh giá y khoa tự động; chunk đúng nguồn vẫn có thể không phù hợp ngữ cảnh.
5. Trước khi công bố, mở từng phiên bản PDF và xác nhận quyền lưu PDF, trích xuất/chia chunk, vector hóa và hiển thị trích dẫn. Ghi căn cứ bằng văn bản/điều khoản. Với bản KB ghép, tất cả tài liệu thành viên phải có xác nhận khớp hash. Server kiểm tra lại hash nội dung và nguồn ở cả trước lẫn sau lập chỉ mục; thiếu hoặc cũ thì từ chối công bố. Đây là ghi nhận của người quản trị, không phải kết luận pháp lý; chỉ xác nhận khi chủ thể có thẩm quyền đã cấp quyền.
6. Chọn **Công bố**. Server lập chỉ mục collection mới, kiểm tra lại hash và xác nhận, rồi đổi con trỏ PostgreSQL trong transaction. Lỗi lập chỉ mục không đổi bản đang phục vụ. Backend kiểm tra con trỏ cho mỗi request, không cần restart. Qdrant phục vụ exact cosine top-4 như công cụ QA hiện tại.
7. **Thu hồi** kèm lý do: đánh dấu bản thu hồi và bỏ con trỏ nếu bản đó đang phục vụ. Không tự quay về bản cũ. Request đang sinh câu trả lời kiểm tra lại con trỏ trước khi trả kết quả; phiên bản đổi thì loại bỏ đáp án/trích dẫn cũ. DB không truy cập được thì KB không sẵn sàng, không dùng snapshot cache cũ. Kiểm định lại bản thu hồi sẽ xóa xác nhận/preview QA cũ; quyền nguồn cần được xác nhận lại theo hash nếu nội dung đổi.

Các collection đã công bố/thay thế được giữ để truy vết; thu hồi dừng sử dụng, không xóa vật lý. Chưa có lịch dọn collection. Collection tạm được dọn bằng `finally`; tiến trình bị kill/mất Qdrant hoặc trạng thái commit DB không xác minh được có thể để lại collection cần kiểm tra thủ công.

Preview và công bố hiển thị kế hoạch tài nguyên chỉ đọc: số chunk candidate, ngưỡng cảnh báo **500 chunk**, RAM/VRAM snapshot và trạng thái điều khiển model. GPU indexing bị khóa nếu model service chưa sẵn sàng hoặc RAM khả dụng dưới **5 GiB**: cần dự trữ tối đa 2 GiB để chuyển reranker sang CPU và giữ 3 GiB headroom cho chuyển embedding. Đây là ngưỡng bảo thủ; endpoint đổi thiết bị vẫn tự kiểm tra headroom tại thời điểm thao tác. Benchmark gần nhất ghi CPU embed 8 đoạn trong 12,93 giây và GPU index 7.080 đoạn trong 188,22 giây. Phạm vi hai phép đo khác nhau, nên dashboard không hứa ETA chính xác.

Lựa chọn **Dành GPU tạm thời cho embedding khi lập chỉ mục** mặc định tắt. Khi bật, server yêu cầu cả model service có đúng identity và device-control đã xác thực; reranker tạm chuyển CUDA→CPU, embedding chuyển CPU→CUDA, chỉ phần index candidate chạy trong phiên này rồi model được khôi phục. Cả hai service khóa inference khi chuyển thiết bị và từ chối nếu thiếu headroom; lỗi khôi phục làm thao tác dừng, không lưu preview/công bố. Checkbox bị khóa nếu health chưa có `device_control_enabled=true` hoặc model identity sai. Kiểm định truy xuất không dùng tùy chọn này vì chỉ embed bộ câu hỏi nhỏ và có thể cần reranker. Token điều khiển được giữ cục bộ, không truyền qua dashboard.

### Ghép nhiều tài liệu thành bản KB chung

Ở đầu danh sách **Phiên bản KB**, mở **Tạo bản KB chung từ các tài liệu đã duyệt**, đặt tên và chọn các phiên bản PDF cần giữ. Một bản mới có thể gồm 1–100 tài liệu; không lồng các bản phát hành vào nhau. Danh sách thành viên và hash được lưu bất biến, không sao chép hoặc đổi mã chunk/provenance. Đoạn trùng cùng nguồn/PDF/vị trí/lớp/mục bị chặn để tránh nhập lặp làm lệch truy xuất; không tự loại bỏ nội dung mà không báo.

Tải candidate của bản mới để biết mã chunk, xây bộ câu hỏi bao phủ toàn bộ tài liệu, rồi chạy lại retrieval/preview/đối chiếu/công bố. Không thừa hưởng QA hay xác nhận từ các bản thành viên. Khi muốn thêm/bớt tài liệu, tạo bản mới với danh sách mong muốn; không sửa danh sách của bản cũ. Chọn tất cả tài liệu cần tiếp tục phục vụ, không chỉ tài liệu vừa nhập.

Thu hồi một phiên bản PDF sẽ thu hồi cả các bản KB chứa nó, bỏ con trỏ nếu một bản liên quan đang phục vụ, và ghi danh sách bị ảnh hưởng trong audit. Không cần tài liệu PDF đã chạy QA riêng mới được thu hồi. Các tài liệu khác không bị thu hồi. Backend cũng kiểm tra trạng thái thành viên để không dùng bản KB có nguồn đã thu hồi. Tạo bản mới bỏ nguồn đó, hoặc kiểm định lại nguồn rồi kiểm định lại bản liên quan; không tự khôi phục bản cũ.

## CSDL và truy cập

Các bảng quản trị gồm `quan_tri_vien`, `phien_quan_tri`, `tac_vu_nhap_tai_lieu`, `chinh_sua_doan_nhap`, `quyet_dinh_trang_nhap`, `tac_vu_phuc_hoi_trang`, `lua_chon_doan_nhap`, `nhat_ky_quan_tri`, `kiem_dinh_kien_thuc`, `xac_nhan_quyen_tai_lieu`, `kho_kien_thuc_dang_dung`, `ban_phat_hanh_kien_thuc`, `tai_lieu_trong_ban_phat_hanh`, `bo_cau_hoi_nhap`, tên cột tiếng Việt không dấu. Có 21 bảng nghiệp vụ, không thay đổi dữ liệu nhật ký. Không dùng SQLite. Một vai trò quản trị đủ cho đồ án cá nhân, chưa cần super admin.

Mật khẩu PBKDF2-SHA256 với salt riêng; DB chỉ lưu hash. Session 8 giờ, cookie HttpOnly/SameSite Strict, DB lưu hash session, kiểm tra Origin và CSRF cho thay đổi dữ liệu. Có giới hạn thử đăng nhập; PDF/metadata hiển thị bằng textContent, không chèn HTML từ tài liệu. Tệp PDF và kết quả nằm trong thư mục runtime riêng theo UUID. Quản trị tài liệu không có API xem ảnh/ghi chú của người dùng.

## Kiểm tra

`test_admin.py` dùng PostgreSQL thật trong schema ngẫu nhiên, xóa schema thử khi xong. Test parser double đọc kết quả của fixture OCR đã chạy thật; không thay việc kiểm thử Docling. Kiểm tra authentication/CSRF, upload, hàng đợi, hash, duyệt transaction, provenance, chặn bảng lỗi, audit, retry và xuất candidate không tự bật QA. Dữ liệu phi y khoa không được công bố cho app.

`smoke_admin.py` đã chạy worker Docling thật qua subprocess trong schema riêng, upload → parse → review → candidate thành công; kết quả ở `SMOKE_RESULT.json`. Browser smoke bằng Edge/Playwright ngày 22/10 đã xác nhận đăng nhập, danh sách tài liệu, biểu mẫu nhập PDF và trạng thái phiên bản KB chưa kiểm định; không submit upload hay thay đổi KB. Xem [bằng chứng](VERIFICATION-BROWSER-2026-10-22.md). Chưa diễn tập các thao tác parse lỗi/khôi phục trang và chưa có usability test. Giữ kiểm thử Gradle và OCR tuần tự trên máy hiện tại để tránh vượt giới hạn bộ nhớ Windows; dùng `gradlew --no-daemon` hoặc dừng daemon sau build.
