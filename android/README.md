# Nhật ký da — bản kỹ thuật 0.4.0-report

Android native Kotlin/Compose, hướng **Nhật ký ấm áp**. Hỏi đáp mặc định dùng KB Bộ Y tế 2023 đang active cho demo local; bản báo cáo candidate là lựa chọn riêng có opt-in. Phân loại ảnh vẫn ở chế độ nghiên cứu, chưa xác nhận hiệu quả y khoa. Xem [hướng dẫn báo cáo](REPORT_GUIDE.md), [BLOCKERS.md](BLOCKERS.md) và [MODEL_AUDIT.md](MODEL_AUDIT.md).

Hướng dẫn chạy toàn bộ dịch vụ, kết nối Android và kiểm thử giao diện: [HUONG_DAN_TEST_TOAN_BO_PROJECT.md](../HUONG_DAN_TEST_TOAN_BO_PROJECT.md). Launcher một click nằm tại [`../run-demo.bat`](../run-demo.bat).

## Chức năng hiện có

- CameraX chụp vào RAM, lấy nét bằng chạm; Photo Picker không cần đọc toàn bộ thư viện. Decode EXIF/sampling, giới hạn cạnh dài 1600 px.
- Trang chủ ưu tiên ảnh gần nhất hoặc bước chụp đầu tiên; nút chụp cố định, điều hướng và các màn thư viện/trợ lý/cài đặt đã đồng bộ hướng nhật ký ảnh.
- Lưu ảnh, tên vùng/vị trí/ghi chú; thêm lần chụp, lọc ngày, chọn hai ảnh bất kỳ cùng vùng, zoom/pan đồng bộ, xem ghi chú đầy đủ.
- Xuất nhật ký một vùng thành PDF qua nơi lưu do người dùng chọn; giữ tỷ lệ ảnh và chia trang ghi chú dài. PDF xuất ra không mã hóa, có xác nhận riêng trước khi chọn nơi lưu.
- PostgreSQL backend chứa UUID và payload AES-GCM: ảnh/metadata mã hóa trên Android trước khi gửi, khóa ở Android Keystore; backup tắt. Android không dùng SQLite/Room theo quy định trường. Preferences chỉ giữ cấu hình/consent/token.
- Consent lưu lên máy chủ/gửi văn bản độc lập và persistent. Consent lưu cục bộ ở prototype không tự chuyển thành quyền gửi lên server; onboarding và storage consent có phiên bản riêng. Thu hồi dừng gửi bản ghi mới; xóa vùng/toàn bộ có xác nhận. Lỗi mạng/giải mã được báo và chặn ghi từ UI. Mất khóa/gỡ app chưa khôi phục được lịch sử.
- TFLite xác minh hash/tensor và fixture so với checkpoint; nút phân loại nghiên cứu trên ảnh đã chọn hiển thị top-3 và energy thử nghiệm, mapping 31 lớp từ nghiên cứu. Không coi điểm là xác suất mắc bệnh.
- Chat/thư viện kết nối backend sau consent. Chỉ gửi câu hỏi người dùng chủ động gửi; không gửi ảnh/hồ sơ/nhật ký. Kho chính đang active cho demo local; bản báo cáo riêng vẫn cần opt-in và xác nhận khi chọn. Tab Hỏi đáp không hiển thị banner trạng thái của bản báo cáo.
- Trợ lý đánh số trích dẫn theo câu trả lời; nguồn có đơn vị phát hành, năm/phiên bản và trang khi KB cung cấp. Cổng quản trị tài liệu cục bộ ở `http://127.0.0.1:8767`, tách khỏi nhật ký người dùng.
- Chế độ mô phỏng riêng trong Cài đặt; nhãn mẫu không xuất hiện trong luồng ảnh thật. Red-flag còn là trạng thái mẫu chờ nội dung chuyên môn.
- Motion Compose/Material, cài đặt giảm chuyển động được giữ qua khởi động lại và tôn trọng cài đặt animation hệ thống. Chưa thêm Lottie/Rive khi chưa chọn asset.

## Chạy

Android Studio mở thư mục này, Run trên Android 8.0+. Có thể chạy toàn bộ demo bằng `../run-demo.bat`; PowerShell thủ công:

```powershell
$env:JAVA_HOME='C:\Program Files\Android\Android Studio\jbr'
$env:ANDROID_HOME="$env:LOCALAPPDATA\Android\Sdk"
.\gradlew.bat assembleDebug testDebugUnitTest lintDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

Backend: xem [hướng dẫn](../server/README.md). PostgreSQL/Qdrant đã dựng trong `app/server/infra`, BGE-M3 ở CPU service 8766. Bật LM Studio Local Server cổng 1234 với model `gemma-4-e2b-it`. Từ `app/server`:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File infra/start-project.ps1
adb reverse tcp:8765 tcp:8765
```

Nối USB → Cài đặt đồng ý gửi văn bản → Thư viện → Tải nội dung thư viện/Mở trợ lý. Script khởi động các dịch vụ đã cài trên máy, BGE-M3 có thể cần thời gian load; LM Studio vẫn cần Local Server và model. Load model vào VRAM không tự tạo kho kiến thức RAG. HTTP localhost chỉ cho debug; release cần endpoint HTTPS và cấu hình triển khai.

## Kiểm thử và OpenSpec

```powershell
.\gradlew.bat testDebugUnitTest lintDebug connectedDebugAndroidTest
# Thêm kiểm tra backend thật sau khi server chạy và adb reverse:
.\gradlew.bat connectedDebugAndroidTest '-Pandroid.testInstrumentationRunnerArguments.localBackend=true'
npm ci
.\node_modules\.bin\openspec.cmd validate --all --strict
```

Camera test chỉ giữ ảnh trong RAM; persistence test dùng token/alias riêng trên PostgreSQL, cần `localBackend=true`. API/LM tests dùng tài liệu tổng hợp phi y khoa; Qdrant test dùng collection riêng và xóa sau test. Kết quả: [VERIFICATION.md](VERIFICATION.md). OpenSpec đã cài cục bộ, baseline/change ở `openspec/`.

Kết quả đợt UI/PDF mới: [UI_NATIVE_V5.md](UI_NATIVE_V5.md). Đặc tả `../../docx/Dac_ta_chuc_nang_va_flow.md`. Đã kiểm tra một số màn ở font 1.5× và chiều rộng logic 360/412dp trên cùng điện thoại; chưa kiểm tra TalkBack, Android cũ, landscape, frame timing, calibration/tập ảnh độc lập và groundedness y khoa. Không sửa protocol nghiên cứu hoặc train lại checkpoint.
