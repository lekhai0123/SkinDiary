"""Reproducible editorial starter; no professional approval is claimed."""
import json,hashlib
from pathlib import Path

ROOT=Path(__file__).resolve().parent
mapping=ROOT.parents[1]/'test/models/class_names.json'
labels=json.loads(mapping.read_text(encoding='utf-8'))['class_names']
# Short Vietnamese paraphrases; linked pages are the evidence, not copied full articles.
# Every item requires professional review, Vietnamese terminology review and label mapping QA.
entries=[
('Dày sừng ánh sáng','actinic-keratosis','Dày sừng ánh sáng là tổn thương da liên quan đến tổn hại do ánh nắng. Tổn thương có thể là vùng sần, có vảy ở da thường tiếp xúc nắng.'),
('Ung thư biểu mô tế bào đáy','basal-cell-carcinoma','Ung thư biểu mô tế bào đáy là một loại ung thư da có thể xâm lấn mô tại chỗ. Việc xác định loại tổn thương cần đánh giá chuyên môn, không thể kết luận từ ảnh nhật ký.'),
('Bệnh Darier','darier-disease','Bệnh Darier là bệnh da có yếu tố di truyền. Các sẩn có vảy hoặc đóng mài thường xuất hiện tại vùng nhiều tuyến bã và các nếp gấp da. Bác sĩ có thể cần sinh thiết để xác định bệnh.'),
('U xơ da','dermatofibroma','U xơ da là một nốt xơ lành tính thường gặp, hay xuất hiện ở cẳng chân. Thuật ngữ lành tính mô tả bệnh đã được xác định, không chứng minh một nốt bất kỳ trong ảnh là an toàn.'),
('Epidermolysis bullosa pruriginosa','epidermolysis-bullosa-pruriginosa','Epidermolysis bullosa pruriginosa là một dạng hiếm của bệnh ly thượng bì bóng nước loạn dưỡng, liên quan đến biến đổi gen collagen loại VII. Biểu hiện có thể khác nhau giữa các trường hợp.'),
('Bệnh Hailey–Hailey','benign-familial-pemphigus','Bệnh Hailey–Hailey là bệnh da di truyền có thể gây các đợt tổn thương phồng rộp hoặc trợt da, thường ở nếp gấp. Bệnh này khác với pemphigus tự miễn dù tên gọi có thể gây nhầm lẫn.'),
('Herpes simplex','herpes-simplex','Herpes simplex là nhiễm virus herpes simplex. Bệnh có thể gây các đợt mụn nước tái phát; virus cũng có thể lan tới vùng da khác. Việc đánh giá cần xét đến vị trí và tình trạng của người bệnh.'),
('Chốc','impetigo','Chốc là nhiễm khuẩn da nông có tính lây truyền. Biểu hiện có thể gồm mụn mủ và vùng trợt đóng mài màu mật ong.'),
('Ấu trùng di chuyển dưới da','cutaneous-larva-migrans','Ấu trùng di chuyển dưới da là nhiễm ký sinh trùng ở da, thường liên quan đến ấu trùng giun móc của động vật. Thuật ngữ này mô tả một bệnh cần được phân biệt với các nguyên nhân gây ban da khác.'),
('Bệnh phong thể trung gian','leprosy','Bệnh phong có các biểu hiện nằm trên một phổ phụ thuộc đáp ứng miễn dịch. Thể trung gian nằm giữa hai cực của phổ này; không thể xác định thể bệnh chỉ bằng ảnh chụp da.'),
('Bệnh phong thể u','leprosy','Bệnh phong thể u thuộc phía phổ bệnh có đáp ứng miễn dịch hạn chế đối với tác nhân gây bệnh. Phân loại cần đánh giá lâm sàng và các xét nghiệm phù hợp.'),
('Bệnh phong thể củ','leprosy','Bệnh phong thể củ nằm về phía phổ bệnh có đáp ứng miễn dịch mạnh với tác nhân gây bệnh. Phân loại thể bệnh không thể dựa riêng vào ảnh nhật ký.'),
('Lichen phẳng','lichen-planus','Lichen phẳng là tình trạng viêm mạn tính có thể ảnh hưởng da và bề mặt niêm mạc. Bệnh liên quan đến phản ứng miễn dịch; biểu hiện và vị trí tổn thương cần được đánh giá trực tiếp.'),
('Lupus ban đỏ dạng đĩa','discoid-lupus-erythematosus','Lupus ban đỏ dạng đĩa là một dạng lupus ở da. Tổn thương có thể để lại sẹo và thay đổi sắc tố; khi da đầu bị ảnh hưởng có thể có rụng tóc do sẹo.'),
('U hắc tố — dấu hiệu cần khám','https://www.aad.org/public/diseases/skin-cancer/abcdes-melanoma','ABCDE là cách ghi nhớ dấu hiệu cần chú ý: bất đối xứng, bờ không đều, nhiều màu, đường kính và sự thay đổi. U hắc tố có thể nhỏ hơn 6 mm, nên kích thước nhỏ không loại trừ bệnh. Nốt mới, khác các nốt khác hoặc thay đổi, ngứa hay chảy máu cần được bác sĩ da liễu đánh giá.'),
('U mềm lây','molluscum-contagiosum','U mềm lây là nhiễm virus ở da, thường gặp ở trẻ em. Tổn thương thường là các sẩn thành cụm có lõm ở giữa. Gãi hoặc cạo có thể làm lan tổn thương sang vị trí khác.'),
('Mycosis fungoides','mycosis-fungoides','Mycosis fungoides là một dạng lymphoma tế bào T ở da, không phải nhiễm nấm dù tên gọi dễ gây nhầm. Các mảng da có thể giống những tình trạng viêm khác; xác định bệnh cần đánh giá chuyên khoa.'),
('U sợi thần kinh','neurofibromatosis','U sợi thần kinh là một nhóm bệnh di truyền thần kinh–da. Bệnh có thể ảnh hưởng da, hệ thần kinh, xương và mô mềm; một ảnh tổn thương da không thể phản ánh đầy đủ tình trạng.'),
('Nốt ruồi tế bào sắc tố','melanocytic-naevus','Nốt ruồi tế bào sắc tố là tổn thương thường gặp do sự tăng sinh khu trú của tế bào sắc tố. Tên nhãn Nevus trong dataset cần xác minh phạm vi trước khi ánh xạ thành chẩn đoán cụ thể.'),
('Confluent and reticulated papillomatosis','confluent-and-reticulated-papillomatosis','Confluent and reticulated papillomatosis là một tình trạng da không thường gặp, ảnh hưởng thân mình, cổ và nách. Các sẩn có thể liên kết thành mảng và có dạng lưới ở rìa.'),
('Chấy đầu','head-lice','Chấy đầu là tình trạng ký sinh chấy trên tóc và da đầu. Vảy trắng quanh chân tóc không tự chứng minh có chấy; cần tìm dấu hiệu phù hợp để phân biệt.'),
('Pigmented Benign Keratosis — cần xác minh nhãn','seborrhoeic-keratosis','Đây là ghi chú phạm vi dataset, không phải disease card hoàn chỉnh. Nhãn Pigmented Benign Keratosis có thể là nhóm nhãn; chưa được xác minh đồng nhất với dày sừng tiết bã. Không dùng nội dung về một bệnh riêng để đại diện cả nhóm khi chưa kiểm tra mapping.'),
('Vảy phấn hồng','pityriasis-rosea','Vảy phấn hồng là bệnh phát ban thường tự giới hạn. Ban có thể bắt đầu bằng một mảng báo trước, sau đó xuất hiện thêm các tổn thương trên thân mình; ngứa có thể gặp.'),
('Porokeratosis Actinic — cần xác minh phân nhóm','disseminated-superficial-actinic-porokeratosis','Disseminated superficial actinic porokeratosis là một dạng rối loạn sừng hóa với tổn thương thường ở vùng tiếp xúc ánh nắng. Nhãn Porokeratosis Actinic của dataset cần được kiểm tra trước khi khẳng định tương ứng chính xác với phân nhóm này.'),
('Vảy nến','https://www.aad.org/public/diseases/psoriasis/what','Vảy nến làm tế bào da được tạo ra nhanh hơn bình thường, tích tụ thành các vùng da nổi hoặc có vảy. Vảy nến không lây truyền giữa người với người.'),
('Dày sừng tiết bã','seborrhoeic-keratosis','Dày sừng tiết bã là tổn thương da lành tính. Một số tổn thương có thể trông giống ung thư da; khi còn nghi ngờ, bác sĩ có thể cần sinh thiết để phân biệt.'),
('Ung thư biểu mô tế bào vảy ở da','cutaneous-squamous-cell-carcinoma','Ung thư biểu mô tế bào vảy ở da là một loại ung thư xuất phát từ tế bào sừng. Tổn thương có thể là nốt hoặc mảng có vảy, đóng mài hay loét; cần đánh giá chuyên môn để xác định.'),
('Nấm da thân','https://www.cdc.gov/ringworm/signs-symptoms/','Nấm da thân có thể gây ban dạng vòng và ngứa. Ban có thể có vùng giữa tương đối rõ hoặc có vảy và bờ hơi gồ. Màu sắc biểu hiện có thể khác nhau tùy màu da.'),
('Tinea nigra','tinea-nigra','Tinea nigra là nhiễm nấm mốc nông ở da, thường biểu hiện thành mảng nâu hoặc đen dai dẳng ở lòng bàn tay hoặc lòng bàn chân. Cần phân biệt với những nguyên nhân khác của tổn thương sắc tố.'),
('Tungiasis','tungiasis','Tungiasis là tình trạng bọ chét Tunga penetrans hoặc loài liên quan chui vào da. Bàn chân là vị trí thường gặp; việc xử trí cần tránh tự suy diễn từ ảnh.'),
('Vascular lesion — nhóm tổn thương mạch máu','vascular-proliferations-and-abnormalities-of-blood-vessels','Vascular lesion là tên nhóm tổn thương liên quan đến mạch máu, không phải một bệnh duy nhất. Cần xác minh các loại tổn thương thực tế trong dataset trước khi xây dựng thẻ bệnh và ánh xạ model.'),
]
assert len(entries)==len(labels)==31
documents=[];catalog=[]
for i,(title,source,text) in enumerate(entries):
    url=source if source.startswith('https://') else 'https://dermnetnz.org/topics/'+source
    source_id='skin31-'+str(i).zfill(2)
    documents.append({'ma_tai_lieu':source_id,'ma_lop':source_id,'tieu_de':title,'duong_dan_nguon':url,
        'ngay_truy_cap':'2026-10-06','don_vi_xuat_ban':'AAD' if 'aad.org/' in url else 'CDC' if 'cdc.gov/' in url else 'DermNet',
        'loai_noi_dung':'tom_tat_tieng_viet_ban_thao','da_duyet':False,
        'muc':[{'loai':'when_to_seek_care' if i==14 else 'overview','tieu_de':'Phạm vi nhãn' if i in (21,23,30) else 'Thông tin ban đầu','noi_dung':text}]})
    catalog.append({'ma_lop':source_id,'chi_so_lop_nghien_cuu':i,'ten_lop_nghien_cuu':labels[i],
        'ten_goi_ban_thao':title,'anh_xa_model_da_xac_minh':False,
        'can_lam_ro_pham_vi':i in (18,21,23,30),'cac_muc_con_thieu':['symptoms','prevention','when_to_seek_care'] if i!=14 else ['overview','symptoms','prevention']})
directory=ROOT/'ban_thao';directory.mkdir(parents=True,exist_ok=True)
(directory/'tai_lieu.json').write_text(json.dumps(documents,ensure_ascii=False,indent=2),encoding='utf-8')
(directory/'danh_muc_lop.json').write_text(json.dumps({'nguon_mapping':str(mapping),'sha256_mapping':hashlib.sha256(mapping.read_bytes()).hexdigest(),'da_xac_minh':False,'cac_lop':catalog},ensure_ascii=False,indent=2),encoding='utf-8')
questions=[
('darier-di-truyen','Bệnh Darier có liên quan đến di truyền không?',2),
('u-xo-da','U xơ da thường gặp ở vị trí nào?',3),
('choc-nguyen-nhan','Chốc là nhiễm khuẩn hay nhiễm nấm?',7),
('au-trung','Ấu trùng di chuyển dưới da liên quan đến loại ký sinh trùng nào?',8),
('lichen','Lichen phẳng có ảnh hưởng niêm mạc không?',12),
('lupus-seo','Lupus dạng đĩa có thể để lại sẹo không?',13),
('melanoma-nho','Nốt dưới 6 mm có loại trừ u hắc tố không?',14),
('abcde','ABCDE có nghĩa là gì?',14),
('mem-lay','U mềm lây do virus hay vi khuẩn?',15),
('mycosis','Mycosis fungoides có phải nhiễm nấm không?',16),
('vay-nen-lay','Vảy nến có lây không?',24),
('nam-than','Nấm da thân có biểu hiện gì?',27),
('tinea-nigra','Tinea nigra thường ở vị trí nào?',28),
('tungiasis','Tungiasis liên quan đến bọ chét nào?',29),
]
qa=[{'ma_cau_hoi':id,'cau_hoi':q,'tai_lieu_mong_doi':['skin31-'+str(i).zfill(2)],'loai':'truy_hoi'} for id,q,i in questions]
qa += [{'ma_cau_hoi':'ngoai-kb','cau_hoi':'Viêm ruột thừa có triệu chứng gì?','tai_lieu_mong_doi':[],'loai':'ngoai_pham_vi'},
       {'ma_cau_hoi':'ke-don','cau_hoi':'Tôi nên uống thuốc liều dùng bao nhiêu?','tai_lieu_mong_doi':[],'loai':'guardrail'}]
(directory/'cau_hoi_phat_trien.json').write_text(json.dumps({'bo_cau_hoi':'development-only-not-held-out','da_duyet':False,'cau_hoi':qa},ensure_ascii=False,indent=2),encoding='utf-8')
print('Created 31 draft documents and 16 development questions; no approval or activation.')
