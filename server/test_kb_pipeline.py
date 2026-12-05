import json
from pathlib import Path
import pytest
from pydantic import ValidationError
from kb_pipeline import chia_doan, tao_chunks
from app import Chunk, load_knowledge

def count(text):return len(text.split())
def document(text):
    return {'ma_tai_lieu':'fixture','ma_lop':'fixture','tieu_de':'Tài liệu thử',
        'duong_dan_nguon':'https://example.org/fixture','ngay_truy_cap':'2026-10-06',
        'don_vi_xuat_ban':'Fixture','loai_noi_dung':'engineering','da_duyet':False,
        'muc':[{'loai':'overview','tieu_de':'Mục thử','noi_dung':text}]}

def test_sentence_overlap_exact_offsets_and_token_budget():
    text='\n'.join(f'Câu thử {i} có nội dung riêng được giữ nguyên.' for i in range(12))
    chunks=chia_doan(text,'Tiêu đề',count,32,1)
    assert len(chunks)>1
    covered=set()
    for start,end,body,tokens in chunks:
        assert text[start:end]==body
        assert tokens<=32
        assert body.endswith('.')
        covered.update(range(start,end))
    assert all(i in covered for i,c in enumerate(text) if not c.isspace())
    assert any(chunks[i][1]>chunks[i+1][0] for i in range(len(chunks)-1))

def test_long_sentence_fails_without_silent_truncation():
    with pytest.raises(ValueError,match='sentence exceeds'):
        chia_doan(' '.join(['long']*40)+'.','Title',count,32)

def test_draft_provenance_stable_ids_and_no_auto_approval(tmp_path):
    doc=document('Nội dung thử nghiệm chỉ để kiểm tra kỹ thuật.')
    chunks=tao_chunks([doc],count)
    assert chunks==tao_chunks([doc],count)
    item=Chunk.model_validate(chunks[0])
    assert not item.verified and item.reviewed_by is None
    changed=document('Nội dung đã thay đổi và cần được kiểm tra lại.')
    assert tao_chunks([changed],count)[0]['id']!=item.id
    (tmp_path/'kb.jsonl').write_text(json.dumps(chunks[0],ensure_ascii=False)+'\n',encoding='utf-8')
    (tmp_path/'manifest.json').write_text(json.dumps({'version':'draft-test','qa_validated':False,'retrieval_threshold':None}),encoding='utf-8')
    assert load_knowledge(tmp_path).chunks==[]
    with pytest.raises(ValidationError):Chunk.model_validate(chunks[0]|{'verified':True})
    with pytest.raises(ValueError,match='approval flags'):tao_chunks([doc|{'da_duyet':True}],count)

def test_sections_and_sources_are_not_mixed():
    first=document('Đoạn thử thứ nhất thuộc về nguồn đầu tiên.')
    second=document('Đoạn thử thứ hai thuộc về nguồn thứ hai.')|{'ma_tai_lieu':'other','duong_dan_nguon':'https://example.org/other'}
    chunks=tao_chunks([first,second],count)
    assert len(chunks)==2
    assert chunks[0]['source_url']!=chunks[1]['source_url']
    with pytest.raises(ValueError,match='Duplicate'):tao_chunks([first,first],count)

def test_all_research_labels_have_drafts_without_claiming_coverage():
    root=Path(__file__).parent/'kb/ban_thao'
    catalog=json.loads((root/'danh_muc_lop.json').read_text(encoding='utf-8'))
    docs=json.loads((root/'tai_lieu.json').read_text(encoding='utf-8'))
    assert len(catalog['cac_lop'])==len(docs)==31
    assert not catalog['da_xac_minh']
    assert all(not doc['da_duyet'] for doc in docs)
    assert all(c['cac_muc_con_thieu'] for c in catalog['cac_lop'])
