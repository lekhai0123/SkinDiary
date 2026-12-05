from source_context import enrich_context, heading_text
from test_app import CHUNK


def part(index,text,document='doc'):
    return CHUNK.model_copy(update={'id':f'{document}-{index}','ma_tai_lieu':document,'chi_so_muc':index,'text':text,'pages':[index+1]})


def test_heading_is_inherited_without_editing_canonical_text_or_crossing_documents():
    sources=[part(1,'BỆNH SARCOIDOSE'),part(2,'1.3. Căn nguyên'),part(3,'Nguyên nhân của bệnh chưa rõ ràng.'),part(4,'TRỨNG CÁ (Acnes)'),part(5,'Các cơ chế của bệnh trứng cá.'),part(6,'Nội dung tài liệu khác.','other')]
    result=enrich_context(sources)
    assert result[2].title.endswith('BỆNH SARCOIDOSE')
    assert result[4].title.endswith('TRỨNG CÁ (Acnes)')
    assert result[2].text==sources[2].text and result[2].provenance['context_heading']['id']=='doc-1'
    assert result[5].title==sources[5].title


def test_chapter_resets_context_and_generic_headings_are_not_disease_titles():
    for text in ['ĐẠI CƯƠNG','CHẨN ĐOÁN','1. ĐIỀU TRỊ','BỘ Y TẾ']:
        assert heading_text(text) is None
    result=enrich_context([part(1,'VẢY NẾN'),part(2,'Chương 12 BỆNH LÝ PHẦN PHỤ CỦA DA'),part(3,'Nội dung chưa xác định mục.')])
    assert result[2].title==CHUNK.title
