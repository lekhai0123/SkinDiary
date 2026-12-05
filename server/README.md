# Trợ lý cục bộ có nguồn

Bản báo cáo trên điện thoại: [hướng dẫn 0.4.0-report](../android/REPORT_GUIDE.md). `infra/start-report.ps1` là launcher riêng cho report candidate; collection report tách khỏi KB chính. `/api/report/chat` bắt buộc opt-in và gắn nhãn chưa kiểm định. Luồng hỏi đáp mặc định dùng KB chính đã publish cho demo.

FastAPI `127.0.0.1:8765`, PostgreSQL `127.0.0.1:54329`, Qdrant `127.0.0.1:6333`, BGE-M3 CPU `127.0.0.1:8766`, Gemma LM Studio `127.0.0.1:1234/v1`. PostgreSQL là DB nghiệp vụ và Qdrant là vector DB đã chốt theo người dùng. Android không dùng SQLite/Room.

Để chạy cả backend và Android demo bằng một lượt, xem [hướng dẫn test giao diện](../HUONG_DAN_TEST_TOAN_BO_PROJECT.md) và nhấp đúp `../run-demo.bat` từ thư mục `app`.

Contract API Android đang ở phiên bản `1.0.0`, công bố trong OpenAPI và header `X-API-Version`; các URL cũ được giữ tương thích. Xem [API contract](BACKEND-API-CONTRACT-1.0.md).

Pipeline: BGE-M3 dense 1024 chiều → Qdrant Cosine lọc version/verified → canonical KB whitelist → Gemma chọn câu nguyên văn → kiểm tra quote/source → trả nguồn/footer. KB demo local hiện dùng `pdf-62b05c7721ae4ff18f123886d83a2a9a` (7.080 đoạn), theo tài liệu Bộ Y tế 2023 mà chủ đồ án chọn. Đây là corpus demo của đồ án, không phải xác nhận hiệu quả lâm sàng. BM25 chỉ còn test double; không dùng Nomic thay BGE-M3.

## Cài/chạy

Từ `app/server`, Python 3.13:

```powershell
python -m venv ../.venv
../.venv/Scripts/python.exe -m pip install -r requirements.txt
../.venv/Scripts/python.exe -m uvicorn app:app --host 127.0.0.1 --port 8765 --no-access-log
```

Chat không lưu câu hỏi/hội thoại/ảnh trong backend; journal API riêng lưu ciphertext sau consent trên điện thoại. Access log FastAPI/embedding tắt. LM Studio lưu nội dung inference vào local server logs: scan ngày 21/10/2026 từng tìm thấy câu hỏi thử nghiệm; không trích nội dung. Kiểm kê metadata ngày 22/10 có 74 file `.log` / 53.507.089 byte; một marker tổng hợp cũ không xuất hiện. Đây chỉ là phép kiểm tra một marker trên file hiện có, không chứng minh history, telemetry, định dạng log khác hoặc log về sau không lưu nội dung. Xem [retention review](BACKEND-RETENTION-REVIEW-2026-10-22.md); không tự xóa log và không đưa dữ liệu sức khỏe thật vào LM Studio trước khi chốt quyền truy cập/retention.

LM Studio API authentication is enabled. Keep its token only in the ignored `server/.env`; never print it, pass it as a process argument, or include it in screenshots/handoff files. `run-demo.bat` starts LM Studio/model before project services and requires `/api/health` to report `chat_ready=true` before opening Android.

Historical note: prior token/authentication and unpublished-KB diagnostics below are incident history. Check current state with `infra/status-project.ps1` and `/api/health` before testing.

## Khởi động các dịch vụ trên máy hiện tại

Binaries đã tải vào `infra/runtime`: PostgreSQL 17.6 từ EDB, Qdrant 1.19.2 từ GitHub chính thức (đối chiếu digest release). Dữ liệu/credentials không đưa vào git. PowerShell:

```powershell
.\infra\status-project.ps1
.\infra\start-project.ps1
.\infra\stop-project.ps1 -WhatIf
.\infra\stop-project.ps1
.\infra\restart-project.ps1 -WhatIf
.\infra\restart-project.ps1
adb reverse tcp:8765 tcp:8765
```

Tùy chọn tự khởi chạy backend sau khi tài khoản Windows đăng nhập (không cần quyền Administrator):

```powershell
.\infra\setup-project-autostart.ps1
# Gỡ lịch tự khởi chạy
.\infra\setup-project-autostart.ps1 -Remove
```

Tác vụ `DATN-Local-Backend-At-Logon` chờ 30 giây rồi gọi `start-project.ps1` trong phiên tương tác hiện tại, dùng quyền Limited và bỏ qua lần chạy trùng. Script chỉ khởi chạy các dịch vụ do launcher dự án quản lý; LM Studio/server/model vẫn do người dùng tự mở. Có thể xem lịch trong Windows Task Scheduler hoặc kiểm tra kết quả gần nhất bằng `Get-ScheduledTaskInfo -TaskName 'DATN-Local-Backend-At-Logon'`. Chạy thủ công tác vụ chỉ kiểm tra được launcher; cần một lần đăng xuất/đăng nhập hoặc reboot thật để nghiệm thu khôi phục tự động.

`status-project.ps1` chỉ đọc trạng thái và không dừng/khởi động tiến trình; mã thoát `2` nghĩa là có service dừng, stale, unhealthy hoặc bind ngoài loopback. Nó kiểm tra địa chỉ bind của các listener, health/model identity và Python executable với runtime config; chi tiết API liệt kê đồng thời từng nguyên nhân chưa sẵn sàng trong KB, model và retrieval. `start-project.ps1` gọi script hạ tầng, khởi động BGE-M3 và FastAPI ẩn nếu cổng chưa có listener. Launcher API/admin/reranker kiểm tra health cùng model identity khi service đã chạy và từ chối coi listener stale/lạ là service hợp lệ. Lúc khởi động, `Wait-LocalServiceReady` giới hạn thời gian chờ; nếu hết giờ, nó chỉ dừng đúng `Process` handle do `Start-Process` vừa tạo, không dò hoặc kill theo port. Tiến trình sẵn sàng được ghi file sở hữu trong `infra/runtime` (ignored). `stop-project.ps1 -WhatIf` chỉ báo những thao tác dự kiến; chạy không có `-WhatIf` sẽ yêu cầu xác nhận, chỉ dừng tiến trình có PID, executable, command line và thời điểm tạo khớp record; PostgreSQL được dừng qua `pg_ctl` với đúng data directory. Worker nhận yêu cầu dừng mềm và thoát sau khi xong tài liệu hiện tại; nếu quá 30 giây thì script để marker, giữ PostgreSQL chạy và có thể chạy lại sau. `restart-project.ps1` chỉ thực hiện sau khi preflight xác nhận các listener app có owner record đúng và worker OCR có thể dừng mềm; nếu gặp listener cũ/sai môi trường thì từ chối, không tự kill. Qdrant được giữ nguyên vì chưa có graceful-stop contract. Log và owner records nằm trong `infra/runtime` ignored. Dùng các môi trường/binaries đã cài trên máy này; script không cài dependency và không tự bật server/model LM Studio. Cần chờ embedding load xong. Để chạy từng dịch vụ riêng khi debug:

Để xem collection Qdrant nào đang được cấu hình tham chiếu trước khi quyết định retention, chạy `../.venv/Scripts/python.exe infra/inventory_qdrant_retention.py` từ `app/server`. Đây là dry-run chỉ gọi GET trên loopback, không đọc payload và không xóa; collection chưa rõ owner luôn được đánh dấu giữ lại.

```powershell
.\infra\start-dev.ps1
# Cửa sổ lệnh riêng cho BGE-M3; dùng env Python 3.10 có torch của nghiên cứu,
# dependencies embedding nằm ở venv riêng, không sửa env nghiên cứu.
$env:HF_HOME=(Join-Path (Get-Location) 'embedding/cache')
$env:HF_HUB_DISABLE_XET='1'
.\embedding\.venv\Scripts\python.exe -m uvicorn service:app --app-dir embedding --host 127.0.0.1 --port 8766 --no-access-log
# Cửa sổ khác: FastAPI
..\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8765 --no-access-log
adb reverse tcp:8765 tcp:8765
```

`start-dev.ps1` khởi động background ẩn, bind localhost, xác minh PostgreSQL bằng truy vấn và Qdrant bằng `/collections` với API key; listener chưa xác minh hoặc timeout sẽ báo lỗi. Không cài Windows service hay Docker/WSL. Nếu đổi máy: tải binaries từ [PostgreSQL/EDB](https://www.postgresql.org/download/windows/) và [Qdrant releases](https://github.com/qdrant/qdrant/releases), giải nén vào hai thư mục runtime tương ứng; tạo embedding venv và cài `embedding/requirements.txt` cùng PyTorch CPU phù hợp.

## Tài khoản quản trị và đổi secret

`start-admin.ps1` gọi `admin_setup.py`. Nếu chưa có tài khoản, lần chạy đầu tạo `admin` với mật khẩu ngẫu nhiên và lưu thông tin đăng nhập vào `infra/runtime/admin-access.txt` (đã ignored khỏi Git); nếu tài khoản đã tồn tại, script không đổi mật khẩu. Không đưa file này vào ảnh chụp/bản bàn giao. Đổi mật khẩu admin bằng:

```powershell
../.venv/Scripts/python.exe infra/change_admin_password.py
```

Lệnh hỏi username và mật khẩu mới hai lần bằng prompt ẩn; mật khẩu tối thiểu 16 ký tự, không nằm trong tham số lệnh hay log. Các phiên admin hiện tại bị thu hồi và sự kiện đổi mật khẩu được ghi audit, không ghi password. Sau khi đổi thành công, file bootstrap chứa mật khẩu cũ được xóa; nếu Windows từ chối xóa, script nhắc xử lý thủ công.

Xoay mật khẩu role PostgreSQL cục bộ bằng:

```powershell
../.venv/Scripts/python.exe infra/rotate_database_secret.py
```

Script tự sinh secret, cập nhật role PostgreSQL và `.env` (ignored), xác minh kết nối mới rồi chỉ in trạng thái thành công/thất bại. Sau khi xoay, cần khởi động lại các client PostgreSQL để nạp DSN mới; trước đó kiểm tra worker không đang xử lý tài liệu. `stop-project.ps1` dừng các process do launcher mới ghi nhận và PostgreSQL qua đúng data directory; worker được yêu cầu dừng sau tác vụ hiện tại, PostgreSQL được giữ lại nếu worker chưa thoát; script không tự restart và hiện để Qdrant chạy. Listener cũ không có owner record sẽ bị bỏ qua, cần kiểm tra và xử lý có chủ đích.

BGE-M3 pin revision `5617a9f61b028005a4858fdac845db406aefb181`, CLS pooling + L2 normalization, CPU 4 threads; giữ VRAM cho Gemma. Endpoint từ chối input quá 1024 token, yêu cầu chia chunk trước khi index; không cắt âm thầm. Nguồn: [BGE-M3 model card](https://huggingface.co/BAAI/bge-m3), [Qdrant collection contract](https://qdrant.tech/documentation/manage-data/collections/).

## PostgreSQL journal

Tên bảng/cột theo yêu cầu trường: `thiet_bi(ma_thiet_bi CHAR(64) PK, ngay_tao TIMESTAMPTZ)` và `lan_ghi_nhan(ma_thiet_bi FK, ma_ghi_nhan UUID, du_lieu_ma_hoa BYTEA, PK(ma_thiet_bi,ma_ghi_nhan))`. `ma_thiet_bi` là SHA-256 của khóa truy cập thiết bị, không phải mã tài khoản. Khóa chính/ngoại cũng có tên tiếng Việt không dấu. POST/GET/DELETE `/api/journal`, POST `/api/journal/delete` giữ contract để Android tiếp tục hoạt động. Bearer token nguyên văn không lưu trên server; truy vấn ownership dùng parameterized SQL. Quota 250 observations/thiết bị, 8 MB ciphertext/ảnh ở bản kỹ thuật.

`schema_tieng_viet.py` chuyển tên schema cũ trong transaction, có thể chạy lại; không tạo bản sao hay xóa bản ghi. Nếu cả bảng cũ và mới cùng tồn tại, migration dừng để kiểm tra. Database máy hiện tại đã sao lưu và đổi tên ngày 06/10/2026, đối chiếu toàn bộ giá trị trước/sau. Riêng module nhật ký người dùng hiện giữ hai bảng kỹ thuật; PostgreSQL toàn backend còn có schema tri thức và quản trị tài liệu theo các migration bên dưới.

Schema khởi tạo theo thứ tự trong `schema_migrations.py`; trạng thái và SHA-256 từng bước được lưu ở bảng `phien_ban_migration`, và PostgreSQL advisory lock tuần tự hóa các lần khởi động đồng thời. Các migration đã ghi ledger là bất biến: thêm thay đổi schema bằng version mới, không chỉnh SQL/hàm migration cũ. Có test trên schema trống, hai startup song song, drift hash và nâng cấp journal cũ. Backup/restore đã được chạy thật: dump PostgreSQL phục hồi vào DB tạm, migration startup chạy idempotent; schema hiện tại có 22 bảng và 212 constraint sau migration 0006. Sáu collection Qdrant phục hồi vào collection tạm với 11.445 điểm. Full-storage Qdrant snapshot cũng đã phục hồi bằng CLI 1.19.2 vào storage tạm mới, đối chiếu đủ 6 collections/11.445 points và dọn process/storage sau bài test.

Backup local: `../.venv/Scripts/python.exe infra/backup_local.py`. Script tạo `pg_dump` custom-format, full-storage snapshot Qdrant và snapshot từng collection; từ chối khi ingestion/QA đang chạy hoặc active KB/collection thay đổi trong lúc sao lưu. Thư mục backup nằm trong `infra/backups/` (ignored; chứa cả dữ liệu nguồn, nên giữ trong vùng lưu trữ riêng tư). Kiểm tra PostgreSQL dump, chạy migration hiện hành và đối chiếu bảng/constraint/pointer trong database tạm bằng `../.venv/Scripts/python.exe infra/verify_backup.py <backup-directory> --postgres-only`; chế độ này không đọc snapshot hay gọi Qdrant. Xác minh đầy đủ PostgreSQL và sáu collection snapshots bằng `../.venv/Scripts/python.exe infra/verify_backup.py <backup-directory>`. Kiểm tra full-storage restore trên Qdrant binary/storage/port tạm bằng `../.venv/Scripts/python.exe infra/verify_qdrant_full_restore.py <backup-directory>`. Các verifier tự dọn target kiểm thử và không sửa collection đang phục vụ.

Ảnh/ghi chú được mã hóa trên Android; server chỉ lưu ciphertext. Consent lưu lên server và gửi chat là hai lựa chọn riêng. Khóa giải mã không lên server. Chưa có login/đa thiết bị/key recovery: gỡ app/mất khóa không đọc lại nhật ký cũ. Cơ chế tài khoản là phần thiết kế tiếp theo, chưa gọi đây là bản production.

## API

- `GET /api/health`: `status` is liveness; `readiness`, `chat_ready`, `kb_ready`, `model_ready`, `model_state`, and `not_ready_reason` describe product readiness. It reads the configured LM Studio model state through `GET /api/v1/models` only; it does not send a prompt or load a model. It does not probe embedding or Qdrant. A 401/403 from the model catalog is exposed as `model_state=auth_error` and `model_auth_error`; response body and credential are never returned.
- `GET /api/kb/version`: version/readiness/retrieval.
- `GET /api/diseases`, `/api/disease/{class_id}`: nội dung có metadata review.
- `POST /api/chat`: `{ "question": "...", "context": [] }`. Context optional MODEL/USER không thành bằng chứng. Field ảnh/KB client bị từ chối.
- `/api/journal` dành riêng ciphertext có token; ảnh không đi vào chat/RAG/LLM.

All LM Studio clients use `LM_STUDIO_API_TOKEN` from `server/.env`. Current authenticated catalog probes return HTTP 200 and API readiness reports the model loaded. Chat still fails closed until a reviewed KB is published. Do not record or transmit the secret; use synthetic data for smoke tests.

### Gemma text-only cho RAG

Lệnh dưới đây từng nạp được Gemma với context 2048 / parallel 1 trong một phiên kiểm thử trước; đây không phải cấu hình đang chạy hiện tại:

```powershell
lms load gemma-4-e2b-it --gpu max -c 2048 --parallel 1 --yes
```

LM Studio tự nhận projector ảnh `mmproj-gemma-4-E2B-it-BF16.gguf` đi kèm Gemma nhưng việc nạp projector crash ở CLIP loader trên runtime hiện có. Vì chatbot RAG chỉ gửi văn bản và ảnh sản phẩm được phân loại bằng EfficientNet, projector được giữ nguyên (không xóa) tại `%USERPROFILE%\.lmstudio\models\lmstudio-community\gemma-4-E2B-it-GGUF\disabled-projector-test\`; profile model là text-only (`vision=false`). Chỉ khôi phục projector về thư mục model khi cần Gemma xử lý ảnh và sau khi kiểm tra lại tương thích runtime. Cấu hình context 4096 từng thất bại khi cấp phát compute buffers; context 2048 / parallel 1 nạp được, và lần smoke lịch sử đạt. Trạng thái đo ngày 22/10/2026 02:40 +07: `lms ps` thấy Gemma `IDLE`, model size 3.43 GB, context 8192, parallel 4; GPU dùng khoảng 4.75 GiB, còn 6.36 GiB; RAM còn 4.15 GiB. Đây chỉ là trạng thái đã nạp, chưa xác nhận inference hiện tại vì token API trả 401 (`model_state=unavailable`). Không unload/reload model để thử khi auth chưa khôi phục.

Windows khởi động lúc 00:26 +07 ngày 22/10/2026. Tại lần kiểm tra 02:40, pagefile C: có kích thước cấp phát 2.816 MiB (đang dùng 807 MiB), pagefile E: 15.159 MiB (đang dùng 1.241 MiB); RAM trống 4.251 MiB. Các owner record cho backend được tạo sau lúc boot, nên trạng thái khỏe hiện tại không chứng minh dịch vụ tự phục hồi sau reboot. Chưa thay cấu hình pagefile trong lượt này; trước tác vụ indexing GPU vẫn cần đạt ngưỡng RAM headroom của coordinator và kiểm tra process sau khi start.

Không nguồn đủ ngưỡng → refused; hỏi liều/kê đơn/tiên lượng/phẫu thuật (bộ chặn thử nghiệm tiếng Việt) → blocked; model lỗi/quote không hợp lệ → trích nguyên văn nguồn fallback. Không stream output chưa kiểm tra. Guardrail engineering chưa thay đánh giá an toàn y khoa.

API giới hạn body `/api/chat` ở 64 KiB trước khi parse JSON; schema tiếp tục giới hạn câu hỏi và context. Cổng admin giới hạn request nhập PDF ở 32 MiB trước khi spool multipart, đồng thời giới hạn file PDF thực ở 30 MiB.

## KB cần bổ sung

Đã có [cổng quản trị tài liệu](admin/README.md) tại `http://127.0.0.1:8767`: nhập PDF, xử lý Docling/OCR trong worker, xem trang gốc, chọn/duyệt chunk theo lớp/mục và xuất candidate có trích dẫn trang. Mỗi PDF tối đa 30 MiB; request multipart tối đa 32 MiB và bị chặn trước khi framework ghi file tạm. Đăng nhập xem `infra/runtime/admin-access.txt` (ignored). Chưa công bố corpus y khoa khi thiếu QA/ngưỡng; thao tác duyệt không tự bật KB trả lời.

Parse chạy trong tiến trình con dùng cùng interpreter OCR của worker để giới hạn thời gian độc lập với API. Mặc định dừng sau 6 giờ; có thể đặt `ADMIN_PARSER_TIMEOUT_SECONDS` từ 60 đến 43.200 giây trong môi trường worker. Worker từ chối khởi chạy nếu RAM khả dụng dưới 768 MiB và giám sát mỗi giây khi parse; nếu chạm ngưỡng này, worker dừng riêng cây tiến trình parser, giữ checkpoint hợp lệ và đánh dấu job lỗi để thử lại khi đủ RAM. Khi timeout, worker cũng dừng parser và tiến trình con; không ghi nhận bản trích xuất dở dang là hoàn tất. Worker cần được restart để nạp bản watchdog mới.

LM Studio must remain loopback-only and its API token must never be written to docs or logs. The prior token was rejected, but the user replaced it; authenticated catalog requests now return HTTP 200 and API reports model_state=loaded. The token only authenticates local API clients: it does not grant MCP permissions, encrypt logs, validate RAG quality, or publish the KB. Keep chat fail-closed until source rights, expert QA, and retention are resolved.

Lưu ý môi trường OCR: Conda `datn` đang dùng Pillow 12.3.0; chuỗi Docling phát hành yêu cầu `Pillow<13`, trong khi pip-audit hiện báo 24 advisory record cho Pillow và bản sửa được nêu là 13.0.0. Không ép cài Pillow 13 bằng `--no-deps` vì sẽ vi phạm dependency của Docling. DATN chỉ nhận PDF; cấu hình parser nay tắt rõ việc giải mã bitmap nhúng qua Pillow (bao gồm JP2), và có regression kiểm tra cấu hình này. Đây là giảm bề mặt tấn công đã kiểm thử, không xóa các advisory còn lại hay thay thế bản vá upstream. OCR vẫn chạy trong tiến trình parser có giới hạn thời gian/tài nguyên và chỉ trên localhost/admin. Xem [security audit](BACKEND-SECURITY-AUDIT-2026-10-21.md).

Đã có pipeline và bộ bản nháp 31 mục, quản lý nguồn/chunk trong PostgreSQL bằng tên tiếng Việt. Xem [hướng dẫn KB](kb/README.md) và [gói kiểm duyệt](kb/ban_thao/GOI_KIEM_DUYET.md). Bản nháp chưa được cấp duyệt hay đưa vào KB trả lời của app.

`data/manifest.json` hiện `qa_validated=false`, `retrieval_threshold=null`. `data/kb.jsonl` mỗi dòng một object có `id`, `class_id`, `title`, `text` (10–4000 ký tự), `section`, `source_url` HTTPS, `verified`, `reviewed_by`, `reviewed_on` YYYY-MM-DD. Section: overview/symptoms/prevention/when_to_seek_care. Chỉ verified chunks được nạp; duplicate id làm nạp thất bại.

Không đặt `verified=true`/`qa_validated=true` nếu chưa review thực tế. Trên cấu hình PostgreSQL hiện tại, công bố qua mục **Phiên bản KB** trong [dashboard admin](admin/README.md): kiểm định truy xuất → tạo/đối chiếu câu trả lời → xác nhận → công bố. Backend đọc con trỏ PostgreSQL, không cần restart để đổi/thu hồi KB. `index_kb.py` là CLI kỹ thuật, không tự chọn bản đang phục vụ; `KB_DIR` chỉ còn đường nạp file cho cấu hình không có provider PostgreSQL. DB credentials/embedding endpoint/collection ở `.env` ignored.

## Kiểm thử

Có [reranker BGE tùy chọn](reranker/README.md) chạy GPU trong Conda datn. Chế độ này cần QA/ngưỡng riêng và xác nhận lại trước khi công bố; không tự bật cho KB đang phục vụ.

```powershell
../.venv/Scripts/python.exe -m pytest -q
../.venv/Scripts/python.exe smoke_lm.py
../.venv/Scripts/python.exe smoke_question_generation.py
../.venv/Scripts/python.exe smoke_grounded.py
$env:RUN_DATABASE_TESTS='1'
../.venv/Scripts/python.exe -m pytest -q
../.venv/Scripts/python.exe smoke_rag.py
# Full-candidate embedding + Qdrant batch benchmark; no QA/publish, uses and deletes a temporary collection:
conda run -n datn python experiments/benchmark_candidate_index.py pdf-62b05c7721ae4ff18f123886d83a2a9a
# Smoke PDF upload -> real Docling worker -> review -> candidate (engineering fixture only):
$env:DOCLING_DEVICE='cpu'; ../.venv/Scripts/python.exe smoke_admin.py
# Single-page recovery smoke; use CPU when VRAM headroom is limited:
$env:PAGE_SMOKE_DOCLING_DEVICE='cpu'; ../.venv/Scripts/python.exe smoke_page_review.py
../.venv/Scripts/python.exe review_thresholds.py
# OCR có dependency riêng trong Conda datn:
conda run -n datn python -m pytest ocr/test_pipeline.py -q
# CPU OCR environment (nếu đã cài):
ocr/.env/python.exe -m pytest ocr/test_pipeline.py -q
# Real Docling matrix trên PDF tổng hợp 5 trang (native, bảng 12 hàng, nhiều ảnh, trang khổ lớn):
$env:DOCLING_DEVICE='cpu'; ocr/.env/python.exe experiments/smoke_parser_matrix.py
```

`pytest -q` chạy test backend trong `app/.venv`; test OCR được tách riêng vì Docling/PyTorch/Tesseract dùng môi trường `datn` hoặc `ocr/.env`. Không bật `RUN_DATABASE_TESTS` nếu không muốn test chạm PostgreSQL/Qdrant thật. Với biến này bật, test dùng schema/collection và định danh ngẫu nhiên rồi dọn sau thử; cần để các service local chạy. Full DB suite đạt 201/201 khi Gemma được unload; trước đó Gemma resident cùng các tiến trình nền đã làm Windows cạn commit và PostgreSQL phục hồi từ crash. Nếu máy còn ít RAM/commit, chạy `lms unload gemma-4-e2b-it` trước suite rồi nạp lại theo profile trên sau khi test xong. `smoke_rag.py` thử BGE-M3 → Qdrant → Gemma bằng corpus tổng hợp trong collection riêng; không bật KB sản phẩm. Hai script live smoke kiểm tra model đã resident trước khi inference; nếu chưa nạp, chúng dừng trước inference và trước khi tạo collection. `review_thresholds.py` replay analyze_b.py bằng stdlib, xuất 6 ngưỡng ứng viên có hash/provenance; dùng test_clean để chọn nên vẫn experimental, không bật model ứng dụng. Đây không phải clinical QA.

Tạo manifest và xác minh ZIP source-only trước khi bàn giao (không chứa `.env`, runtime, model, corpus hoặc backup):

```powershell
../.venv/Scripts/python.exe infra/write_source_manifest.py
../.venv/Scripts/python.exe infra/verify_source_bundle.py
```

Verifier tạo ZIP/giải nén trong thư mục tạm, so SHA-256 với manifest, chạy API từ extraction và yêu cầu `/api/health` trả 200 trong khi `chat_ready=false` và `kb_ready=false` vì package không có runtime secret/KB. Nó tự dừng đúng tiến trình smoke và dọn thư mục tạm.


