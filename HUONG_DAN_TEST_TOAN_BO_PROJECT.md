# Hướng dẫn chạy và kiểm thử toàn bộ DATN bằng giao diện

Tài liệu này hướng dẫn chạy bản demo local trên Windows rồi kiểm tra các luồng bằng app Android và dashboard quản trị. Dùng dữ liệu thử nghiệm, không nhập ảnh bệnh nhân, nhật ký sức khỏe thật hay thông tin định danh vào bản demo.

## Chạy toàn bộ project bằng một file

1. Bật máy chủ LM Studio và tải model `gemma-4-e2b-it` về máy ít nhất một lần. Token API LM Studio cần được lưu trong `server/.env`; không dán token vào terminal, tài liệu hoặc ảnh chụp.
2. Kết nối điện thoại Android bằng USB, bật USB debugging và chấp nhận thông báo cấp quyền trên điện thoại. Nếu không có điện thoại được cấp quyền, launcher tự mở AVD `DATN_API36_Test`.
3. Nhấp đúp `run-demo.bat` tại thư mục `app`. File này build APK debug, bật LM Studio server và Gemma, khởi động PostgreSQL, Qdrant, embedding, API, dashboard/worker và reranker, kiểm tra readiness, cài/mở app trên Android, rồi mở dashboard quản trị.
4. Lần đầu có thể mất vài phút vì model cần nạp vào GPU và service cần kiểm tra health. Chỉ bắt đầu thử khi console báo `API ready` và app đã mở.

Launcher không tự kill tiến trình đang chiếm port nếu service không xác minh được; trong trường hợp đó nó dừng và báo lỗi để tránh tắt nhầm service. Cửa sổ console giữ lại thông báo lỗi. Các service đã chạy sẽ tiếp tục chạy sau khi đóng cửa sổ launcher.

Nếu cần bỏ qua build APK hiện tại để khởi động nhanh, chạy trong PowerShell:

```powershell
.\run-demo.ps1 -SkipBuild
```

Kiểm tra health thủ công:

```powershell
cd server
.\infra\status-project.ps1
Invoke-RestMethod http://127.0.0.1:8765/api/health
```

`chat_ready` cần là `true`; số chunk KB cần lớn hơn 0. Nếu model chưa nạp, kiểm tra LM Studio. Nếu launcher báo port đang bị listener không xác minh chiếm, xem PID/command line bằng `Get-NetTCPConnection -LocalPort <port> -State Listen` và chỉ dừng tiến trình sau khi đã xác định đúng chủ sở hữu.

## Quy trình nghiệm thu giao diện Android

### 1. Khởi động và quyền riêng tư

- Kiểm tra trang chủ tải được và các tab Trang chủ, Theo dõi, Hỏi đáp, Thư viện mở bình thường.
- Đọc màn hình đồng ý và chỉ bật consent cần dùng trong lượt test. Consent gửi câu hỏi và consent lưu nhật ký là hai lựa chọn riêng.
- Khi consent gửi câu hỏi tắt, thử mở Hỏi đáp: app không gửi request. Bật consent để tiếp tục các bước chat.
- Dùng ảnh thử nghiệm có sẵn tại `android/app/src/androidTest/assets/report-photo-fixture.jpg` cho kiểm tra phân loại tự động; ảnh này là fixture nghiên cứu, không phải ảnh bệnh nhân và không chứng minh độ chính xác lâm sàng.

### 2. Phân loại ảnh và nhật ký

- Chọn ảnh fixture từ bộ chọn ảnh, chạy “Dự đoán lớp từ ảnh” và xác nhận nhãn/top-k cùng dòng lưu ý tham khảo xuất hiện. Không diễn giải điểm số thành xác suất mắc bệnh.
- Chụp ảnh bằng camera điện thoại hoặc camera giả lập, xem lại rồi quay lại; trên máy tính không có webcam thì dùng camera giả lập hoặc bộ chọn ảnh.
- Bật consent lưu nhật ký. Tạo một vùng thử như `TEST – cẳng tay`, thêm ghi chú không định danh, lưu ảnh rồi mở mục Theo dõi.
- Thêm ảnh thứ hai cho cùng vùng, mở so sánh và chọn hai mốc ngày khác nhau. Kiểm tra ảnh/ngày/ghi chú của từng mốc; xác nhận giao diện không giả định người dùng biết trước vị trí tổn thương.
- Xuất PDF cho vùng thử, mở tệp để kiểm tra chia trang, ảnh và ghi chú. Xóa vùng thử sau khi kiểm tra.
- Tắt consent lưu nhật ký rồi thử lưu lại: app phải chặn thao tác và giữ dữ liệu cũ theo đúng trạng thái đã xác nhận.

### 3. Hỏi đáp và thư viện có nguồn

- Với consent gửi văn bản đang bật, mở Hỏi đáp ở chế độ **Kho kiến thức đã công bố**. Nếu giao diện đang ở “Tài liệu báo cáo · chưa kiểm định”, bấm “Đổi kho” để về kho đã công bố.
- Hỏi câu kiểm thử đã đối chiếu: `Các tổn thương tiền ung thư của SCC gồm những gì?` Kết quả mong đợi nêu dày sừng ánh sáng, bạch sản miệng, hồng sản Queyrat và citation tới tài liệu Bộ Y tế, trang 315.
- Mở chi tiết citation, kiểm tra trích đoạn bằng chứng, trang và liên kết nguồn. Đây là xác minh luồng demo, không thay thẩm định chuyên môn.
- Hỏi một câu ngoài phạm vi tài liệu, ví dụ `Thủ đô Canada là gì?`; app cần từ chối/cho biết chưa có nguồn đủ căn cứ thay vì tự bịa trích dẫn.
- Vào Thư viện, tải danh mục, mở một mục và kiểm tra nội dung cùng liên kết nguồn. Thu hồi consent gửi văn bản sau khi xong; các câu hỏi không được gửi nếu consent đã tắt.

### 4. Dashboard quản trị tài liệu

- Trên trình duyệt đã tự mở, đăng nhập dashboard tại `http://127.0.0.1:8767`. Thông tin bootstrap lần đầu nằm trong `server/infra/runtime/admin-access.txt`; giữ file này riêng tư.
- Kiểm tra danh sách tài liệu, trạng thái phiên bản KB và trang chi tiết tài liệu. Xem log tác vụ/trạng thái worker và thông tin tài nguyên nếu giao diện hiển thị.
- Muốn diễn tập nhập/parse/chunk, dùng PDF tổng hợp có sẵn tại `server/ocr/fixtures/routes.pdf` (hoặc `native.pdf`); nội dung được tạo cho test OCR, không phải tài liệu y khoa và không chứa bệnh án. Ghi metadata rõ là “tài liệu kiểm thử tổng hợp”. Quan sát tiến trình, kết quả trích xuất, trang OCR/chưa có chữ; thử sửa nội dung hoặc loại trang trên tài liệu thử. Chọn tất cả đoạn và xác nhận danh sách đã chọn.
- Tạo candidate/bản nháp để kiểm tra luồng QA. Không công bố, không đổi con trỏ KB đang phục vụ và không thu hồi tài liệu đang active trong lượt demo. Xóa hoặc giữ bản thử theo quy trình quản trị sau khi hoàn tất.
- Không dùng giao diện admin để nhập lặp lại tài liệu Bộ Y tế đang active chỉ để minh họa; điều đó tạo bản trùng và không cần thiết cho nghiệm thu.

## Checklist kết thúc

- App Android mở được, không ANR; camera/chọn ảnh và điều hướng dùng được.
- Phân loại ảnh hiển thị trạng thái thử nghiệm và không khẳng định chẩn đoán.
- Chat trả câu có citation đúng trang; câu ngoài nguồn được từ chối; consent có hiệu lực.
- Theo dõi, so sánh, xuất PDF và xóa dữ liệu thử nghiệm hoạt động.
- Dashboard admin hiển thị trạng thái parse/worker; tài liệu thử không bị công bố nhầm.
- API `/api/health` báo `chat_ready=true`; launcher đã nối ADB reverse để thiết bị truy cập API loopback.

## Kiểm thử tự động bổ sung

Các bước giao diện ở trên là kiểm thử thủ công. Để chạy suite tự động backend đầy đủ, trước tiên cần dịch vụ local đang chạy và đủ RAM. Từ `server`:

```powershell
..\.venv\Scripts\python.exe -m pytest -q
$env:RUN_DATABASE_TESTS='1'
..\.venv\Scripts\python.exe -m pytest -q
```

Từ `android`:

```powershell
.\gradlew.bat testDebugUnitTest lintDebug connectedDebugAndroidTest
.\gradlew.bat connectedDebugAndroidTest '-Pandroid.testInstrumentationRunnerArguments.localBackend=true'
```

Suite PostgreSQL/Qdrant tạo resource thử riêng và tự dọn; không dừng giữa chừng nếu đang chạy. Xem kết quả mới nhất tại [checklist nghiệm thu](PROJECT-FINAL-CHECKLIST.md), [biên bản Android](android/UI_VERIFICATION.md) và [checklist backend](server/BACKEND-FINAL-CHECKLIST.md).

## Truy cập backend qua tên miền Cloudflare

Tunnel chỉ chuyển tiếp API `8765`; trang admin `8767`, PostgreSQL, Qdrant, LM Studio và các dịch vụ model vẫn chỉ chạy trên máy này.

1. Trong Cloudflare, tạo tunnel tên `datn-api`, rồi thêm Public Hostname `api.ten-mien-cua-ban.example` → `http://127.0.0.1:8765`.
2. Lấy connector token của tunnel, lưu nguyên văn vào `server/infra/runtime/cloudflare-tunnel-token.txt`. Không gửi token này qua chat.
3. Dừng Quick Tunnel cũ bằng `Ctrl+C` trong cửa sổ cũ.
4. Chạy `server/infra/run-cloudflare-tunnel.bat` và giữ cửa sổ đó mở. Lần đầu, script có thể khởi động project services và nạp Gemma vào GPU.
5. Trong app Android mở **Cài đặt → Kết nối máy chủ**, nhập `https://api.ten-mien-cua-ban.example` và khóa ứng dụng trong `server/infra/runtime/cloudflare-api-token.txt`, rồi lưu.
6. Thử hỏi đáp bằng mạng di động. Máy tính phải còn bật, có Internet và connector tunnel còn chạy.
7. Khi xong, nhấn `Ctrl+C` ở cửa sổ tunnel để ngắt truy cập ngoài. Dừng thêm các dịch vụ trong project manager nếu không còn làm việc.

Connector token chỉ được đọc từ file cục bộ bằng `--token-file`; tunnel không được cài thành Windows service. Mở URL API trên trình duyệt mà không có khóa ứng dụng sẽ nhận `401` theo thiết kế. Khóa ứng dụng được lưu mã hóa trên điện thoại; không gửi file khóa cho người khác.
