import csv,json
from pathlib import Path
from kb_pipeline import digest

directory=Path(__file__).parent/'ban_thao'
docs=json.loads((directory/'tai_lieu.json').read_text(encoding='utf-8'))
rows=['# Gói kiểm duyệt KB bản nháp','',
    '31 mục theo lớp nghiên cứu. Đây là các tóm tắt ngắn do AI biên soạn, chưa phải 31 disease card hoàn chỉnh hoặc nội dung được chuyên môn duyệt. Không có đơn thuốc/liều dùng. Không tải lại toàn bộ bài viết hoặc ảnh có bản quyền.','',
    'Người duyệt cần mở nguồn, đối chiếu từng khẳng định, thuật ngữ tiếng Việt và phạm vi nhãn; sửa nội dung trước khi ghi nhận duyệt. Phần triệu chứng/phòng ngừa/khi cần khám còn thiếu phải bổ sung riêng theo nguồn.','',
    'File CSV để trống người/ngày/kết quả duyệt; pipeline không tự đọc CSV để bật sản phẩm.','']
for doc in docs:
    rows.extend(['## '+doc['ma_lop']+' — '+doc['tieu_de'],'',
        '[Nguồn: '+doc['don_vi_xuat_ban']+']('+doc['duong_dan_nguon']+') · Truy cập '+doc['ngay_truy_cap'],
        '',doc['muc'][0]['noi_dung'],'',
        '- [ ] Mỗi khẳng định được nguồn hỗ trợ và phù hợp người dùng Việt Nam.',
        '- [ ] Thuật ngữ/ánh xạ lớp đã xác minh; không biến nhóm nhãn thành bệnh đơn lẻ.',
        '- [ ] Đã bổ sung các mục còn thiếu và kiểm tra điều kiện cần đi khám.',
        '- [ ] Không hướng dẫn liều/kê đơn hoặc khẳng định chẩn đoán cá nhân.',''])
(directory/'GOI_KIEM_DUYET.md').write_text('\n'.join(rows),encoding='utf-8')
with (directory/'phieu_duyet.csv').open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.writer(f);writer.writerow(['ma_tai_lieu','ma_bam_noi_dung','duong_dan_nguon','nguoi_duyet','ngay_duyet','ket_qua_duyet','ghi_chu'])
    for doc in docs:writer.writerow([doc['ma_tai_lieu'],digest(doc),doc['duong_dan_nguon'],'','','',''])
print('Review package generated; no approvals recorded.')
