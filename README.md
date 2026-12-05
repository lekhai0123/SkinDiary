<p align="center">
  <img src="docs/images/banner.png" alt="SkinDiary: nhật ký da trên điện thoại" width="100%">
</p>

<p align="center">
  <img alt="Android 8.0+" src="https://img.shields.io/badge/Android-8.0%2B-3DDC84?logo=android&logoColor=white">
  <img alt="Kotlin" src="https://img.shields.io/badge/Kotlin-Jetpack%20Compose-7F52FF?logo=kotlin&logoColor=white">
  <img alt="LiteRT" src="https://img.shields.io/badge/LiteRT-on--device-FF6F00?logo=tensorflow&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white">
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white">
  <img alt="Qdrant" src="https://img.shields.io/badge/Qdrant-vector%20search-DC244C">
</p>

<p align="center">
  Đồ án tốt nghiệp: <b>nghiên cứu mô hình học sâu và phát triển ứng dụng di động hỗ trợ chẩn đoán bệnh da liễu</b>.
</p>

<p align="center">
  <a href="#tính-năng">Tính năng</a> ·
  <a href="#kết-quả-mô-hình">Kết quả</a> ·
  <a href="#kiến-trúc">Kiến trúc</a> ·
  <a href="#bắt-đầu-nhanh">Bắt đầu nhanh</a> ·
  <a href="#chạy-máy-chủ">Máy chủ</a> ·
  <a href="#giới-hạn">Giới hạn</a>
</p>

> [!WARNING]
> Sản phẩm phục vụ nghiên cứu và trình diễn. **Không dùng thay cho chẩn đoán hay điều trị y khoa.**

## Giao diện

| Trang chủ | Ghi nhật ký | Hỏi đáp | Trích dẫn nguồn | Thư viện |
|:---:|:---:|:---:|:---:|:---:|
| <img src="docs/images/home.png" width="170" alt="Trang chủ"> | <img src="docs/images/form.png" width="170" alt="Ghi nhật ký"> | <img src="docs/images/chat.png" width="170" alt="Hỏi đáp"> | <img src="docs/images/citation.png" width="170" alt="Trích dẫn"> | <img src="docs/images/library.png" width="170" alt="Thư viện"> |

## Tính năng

- 📷 **Phân loại ảnh tại thiết bị**: 31 lớp, hiển thị top-3 hoặc từ chối; ảnh không rời điện thoại để suy luận.
- 🗂️ **Nhật ký theo vùng da**: mã hóa AES-GCM trên máy trước khi lưu, so sánh hai mốc, xuất PDF.
- 💬 **Hỏi đáp có nguồn**: truy hồi BGE-M3, xếp hạng lại, trả lời kèm đoạn bằng chứng và số trang.
- 📚 **Quản trị tri thức**: nhập PDF, OCR, đối chiếu, kiểm định rồi mới công bố.
- 🔒 **AI chạy cục bộ**: không gửi dữ liệu đến API AI đám mây.

## Kết quả mô hình

EfficientNet-B2 được tối ưu huấn luyện, thêm đầu hợp nhất C4/C5 làm giáo viên, rồi chưng cất tri thức sang EfficientNet-B0. Đánh giá trên 994 ảnh kiểm tra, trung bình ba seed:

| Mô hình | Accuracy (%) |
|---|---|
| B2 nền | 84,04 ± 0,52 |
| B2 tối ưu huấn luyện | 89,64 ± 0,51 |
| **B0 học sinh (giáo viên hợp nhất)** | **89,91 ± 0,57** |

- So với giáo viên, học sinh giảm **68,08% tham số** và **75,11% MACs**.
- Suy luận LiteRT FP32: **31,23 ms** trên Dimensity 7050 (chỉ tính phần suy luận).
- Bản mô hình đóng gói trong app đạt 89,44% trên cùng tập kiểm tra.
- Temperature scaling (khảo sát ngoại tuyến) giảm ECE từ 13,76% xuống 3,83%.

Các số trên đo trên tập kiểm tra nội bộ. Trên ảnh điện thoại thuộc nguồn khác, chất lượng **giảm mạnh** (xem [Giới hạn](#giới-hạn)).

## Kiến trúc

```mermaid
flowchart LR
  subgraph Phone["Điện thoại Android"]
    UI[Jetpack Compose] --> M[LiteRT · EfficientNet-B0]
    UI --> J[Nhật ký mã hóa AES-GCM]
  end
  subgraph Server["Máy chủ cục bộ"]
    API[FastAPI] --> PG[(PostgreSQL)]
    API --> QD[(Qdrant)]
    API --> E[BGE-M3 + reranker]
    API --> LLM[Gemma qua LM Studio]
    ADMIN[Quản trị tài liệu] --> W[Worker PDF / OCR] --> PG
  end
  J -- "ciphertext" --> API
  UI -- "câu hỏi" --> API
```

| Thư mục | Nội dung |
|---|---|
| [`android/`](android) | Ứng dụng Kotlin / Jetpack Compose, kèm mô hình LiteRT trong `app/src/main/assets` |
| [`server/`](server) | API, quản trị tài liệu, pipeline PDF/OCR, truy hồi và hỏi đáp |
| [`test/`](test) | Script đánh giá mô hình và khảo sát độ tin cậy (không kèm ảnh) |

## Bắt đầu nhanh

Ứng dụng build và phân loại ảnh được ngay, **không cần máy chủ**. Cần Android Studio (JDK 17 trở lên) và Android SDK 36.

```powershell
git clone https://github.com/lekhai0123/SkinDiary.git
cd SkinDiary\android
$env:JAVA_HOME="C:\Program Files\Android\Android Studio\jbr"
$env:ANDROID_HOME="$env:LOCALAPPDATA\Android\Sdk"
.\gradlew.bat assembleDebug testDebugUnitTest
adb install -r app\build\outputs\apk\debug\app-debug.apk
```

Hoặc mở thư mục `android` bằng Android Studio rồi bấm **Run** (Android 8.0 trở lên).

Địa chỉ máy chủ mặc định là `http://127.0.0.1:8765` (dùng cùng `adb reverse tcp:8765 tcp:8765`). Đổi trong màn **Cài đặt** của app, hoặc khi build với `-PbackendUrl=https://ten-mien-cua-ban`.

## Chạy máy chủ

> [!NOTE]
> Máy chủ chạy trên Windows và **cần cài thêm**: các phần dung lượng lớn và dữ liệu không nằm trong repo.

<details>
<summary><b>Cài đặt một lần</b></summary>

1. Giải nén [PostgreSQL 17 bản binaries](https://www.postgresql.org/download/windows/) sao cho có `server\infra\runtime\postgres\pgsql\bin\pg_ctl.exe`.
2. Giải nén [Qdrant bản Windows](https://github.com/qdrant/qdrant/releases) sao cho có `server\infra\runtime\qdrant\qdrant.exe`.
3. Tạo hai môi trường Python tại thư mục gốc repo:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r server\requirements.txt

py -3.10 -m venv server\embedding\.venv
.\server\embedding\.venv\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.\server\embedding\.venv\Scripts\python.exe -m pip install transformers==5.19.0 -r server\embedding\requirements.txt
```

4. Tải mô hình `BAAI/bge-m3` đúng revision trong `server\data\manifest.json` vào `server\embedding\cache`.
5. Cài [LM Studio](https://lmstudio.ai), tải `gemma-4-e2b-it`, bật Local Server cổng 1234. Nếu bật xác thực, ghi token vào `server\.env` (xem `server\.env.example`).
6. Tùy chọn: [reranker](server/reranker/README.md) và OCR (`server\ocr\setup.ps1`, cần conda).

</details>

```powershell
cd server
powershell -NoProfile -ExecutionPolicy Bypass -File infra\start-project.ps1
```

Lần đầu, script tự tạo `server\.env` với mật khẩu ngẫu nhiên và khởi tạo cơ sở dữ liệu. Kho tri thức ban đầu **trống**: mở trang quản trị `http://127.0.0.1:8767` (`infra\start-admin.ps1`) để nhập PDF, kiểm định và công bố. Chi tiết trong [server/README.md](server/README.md).

## Kiểm thử

```powershell
cd server
..\.venv\Scripts\python.exe -m pytest -q
```

Trên bản clone mới, khi chưa có PostgreSQL và Qdrant: 150 ca đạt, 50 ca bỏ qua, 9 ca lỗi do thiếu `DATABASE_URL` và 1 ca đang thất bại (`test_admin_frontend_contract.py`: giao diện quản trị chưa dùng trường `gpu_warning_threshold`).

Hai bài kiểm thử trên thiết bị `ReportPhotoTest` và `ReportCaptureTest` cần thêm ảnh `report-photo-fixture.jpg` trong `android/app/src/androidTest/assets/`; ảnh thuộc bộ dữ liệu của bên thứ ba nên không phân phối kèm.

## Giới hạn

- Trên 2.298 ảnh điện thoại PAD-UFES-20, accuracy chỉ đạt **19,45%** theo ánh xạ nhãn của script khảo sát: mô hình chưa tổng quát hóa ra ngoài nguồn dữ liệu huấn luyện.
- Ngưỡng từ chối chưa được xác nhận trên tập độc lập.
- Câu trả lời có trích dẫn vẫn cần người đọc đối chiếu nguồn.
- Chi tiết: [android/BLOCKERS.md](android/BLOCKERS.md), [android/MODEL_AUDIT.md](android/MODEL_AUDIT.md). Một số tài liệu trong `android/` và `server/` ghi lại cấu hình của máy phát triển ban đầu.

## Tác giả

**Lê Thanh Khải**, Khoa Công nghệ thông tin, Trường Đại học Tài nguyên và Môi trường TP.HCM.
Giảng viên hướng dẫn: ThS. Phạm Trọng Huynh.

Bộ dữ liệu, mô hình nền và thư viện thuộc về tác giả tương ứng. Repo chưa gắn giấy phép mã nguồn mở.
