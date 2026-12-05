# Audit model — 06/10/2026

Checkpoint `final_b0_kd_student_final.pth` do người dùng chỉ định tại project Android. Tải `weights_only=True`, strict load vào `timm efficientnet_b0`, 31 đầu ra; không train lại.

| Artifact | SHA-256 |
|---|---|
| Checkpoint | `f3789667b645e66e60bd5ce89920b6cbd7eac059239b1d1a63dac4b1a03dcd3e` |
| TFLite `../../run/student_fp32.tflite` | `cb56c3e6e820f63b3234b91143803c6aad1187068b1d96b5dd9daa2202592631` |

TFLite được copy vào assets. Input FLOAT32 **NCHW `[1,3,224,224]`**, output FLOAT32 `[1,31]` logits; không có feature vector 1280 chiều. Theo dõi dựa feature chưa lấy được từ artifact này.

`tools/audit_model.py` xuất hash/reference Python vào `model_audit.json`. `ModelContractTest` kiểm tra tensor/hash và sai số `<0.01` trên CPH2603 Android 16: fixture zero normalized và RGB pattern kiểm tra thứ tự kênh/ImageNet normalization. Kết quả cuối xem VERIFICATION.md.

Fixture tổng hợp không chứng minh accuracy hay preprocessing trên ảnh thực. Pipeline nghiên cứu: EXIF → RGB → resize bilinear 224 → /255 → mean `[0.485,0.456,0.406]`, std `[0.229,0.224,0.225]` → CHW. Resize Android/Pillow và mapping 31 lớp vẫn cần parity/version cùng config.

**Chưa bật nhãn bệnh cho ảnh thật.** Thiếu ngưỡng quality/energy, calibration và config đã kiểm chứng. Gate 0 summary không thay tập test độc lập. Helper hiện dùng energy dương `T*logsumexp(logits/T)` (cao hơn thiên về ID); không tự đổi sang quy ước âm rồi dùng lại ngưỡng cũ.

Đã đọc nghiên cứu `app/test/analyze_b.py`: các ngưỡng là percentile trên `test_clean`. Checkpoint `app/test/models/student_b0.pth` có SHA-256 **trùng** checkpoint người dùng chỉ định. `server/review_thresholds.py` replay thành `data/threshold_candidates.json`, 6 ứng viên confidence/energy giữ ID 95%/90%/80%, ghi hash CSV/checkpoint và đánh dấu chọn trên test. Đây là đầu vào cho thực nghiệm tiếp theo, chưa phải validated config; không ghi đè nghiên cứu gốc.

Ngày 11/10: đã thêm luồng phân loại nghiên cứu riêng trong app, dùng mapping gốc từ `app/test/models/class_names.json`, RGB/ImageNet/NCHW và energy thử nghiệm 4.24598772. `userPredictionsAvailable=false` vẫn biểu thị chưa có sàng lọc đã kiểm định; không chặn luồng nghiên cứu được ghi nhãn riêng. Bước tiếp theo cho sử dụng ngoài báo cáo: parity ảnh/mapping trên tập lớn → calibration/validation → test độc lập và phân tích failure. Không đổi protocol để đạt tiến độ.


## Recheck of the supplied threshold study - 2026-10-22

Ran `app/test/analyze_b.py` with the existing Conda `datn` environment against the user's `outputs/per_image.csv`; the research files and checkpoint were not modified. The run reports 0.8944 accuracy on `test_clean` (ECE 0.1412), but only 0.1945 accuracy on 2,298 PAD-UFES smartphone images. In the 235-image clinical-photo subset, accuracy was 0.0468; the dermoscopic subset was 0.2113.

The 6 confidence/energy threshold candidates are selected on `test_clean` itself (`selection_leaks_test=true`) and Tier C image-quality data is absent. At the 95% ID-retention energy threshold 4.24598772, 82.8% of PAD images are rejected, but among the 685 retained images accuracy is only 0.3153. This is useful as a research warning/abstention experiment, not as validated clinical screening or user-facing diagnosis.

Decision: keep the uploaded-photo classifier in its explicitly labeled research/demo flow, keep `userPredictionsAvailable=false`, and do not enable medical screening or change the threshold. Existing UI says the score is not disease probability and the threshold is not independently validated. A separate independent validation/calibration set, image-quality tier, preprocessing parity, and expert review are still required.
