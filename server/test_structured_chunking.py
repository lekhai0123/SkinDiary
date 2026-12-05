import copy
import pytest
from test_app import CHUNK
from structured_chunking import make_chunks,validate_derived
from structured_report import StructuredRetriever

def fixtures():
    rows=[];labels={}
    for i,(text,label) in enumerate([
        ('UNG THƯ BIỂU MÔ TẾ BÀO VẢY','section_header'),
        ('(Squamous cell carcinoma - SCC)','text'),
        ('1. ĐẠI CƯƠNG','section_header'),
        ('Khái niệm ung thư trong tài liệu nguồn đã duyệt.','text'),
        ('2. CHẨN ĐOÁN','section_header'),
        ('2.1. Triệu chứng lâm sàng','section_header'),
        ('2.1.1. Tổn thương tiền ung thư','section_header'),
        ('Dày sừng ánh sáng: nội dung của mục thứ nhất.','list_item'),
        ('Bạch sản miệng: nội dung của mục thứ hai.','list_item'),
        ('Hồng sản Queyrat: nội dung của mục thứ ba.','list_item'),
        ('2.1.2. Ung thư tại chỗ','section_header'),
        ('Bệnh Bowen: nội dung của mục khác.','text'),
        ('UNG THƯ BIỂU MÔ TẾ BÀO ĐÁY','section_header'),
        ('Nội dung bệnh khác không được ghép vào bệnh trên.','text')]):
        c=CHUNK.model_dump(mode='json');c.update(id=str(i),text=text,chi_so_muc=i,ma_tai_lieu='doc',pages=[315],provenance={'block_id':i,'pdf_sha256':'pdf'})
        rows.append(c);labels[i]=label
    return rows,labels

def test_context_lists_and_disease_boundaries_preserve_original_sources():
    sources,labels=fixtures();chunks,parents,aliases=make_chunks(sources,labels,lambda s:len(s.split()))
    assert validate_derived(chunks,sources)
    selected=[c for c in chunks if 'Tổn thương tiền ung thư' in c['title']]
    assert len(selected)==1
    assert all(name in selected[0]['text'] for name in ['Dày sừng','Bạch sản','Hồng sản'])
    assert 'Bowen' not in selected[0]['text'] and 'BÀO ĐÁY' not in selected[0]['text']
    assert aliases['SCC']=='UNG THƯ BIỂU MÔ TẾ BÀO VẢY'
    assert len(chunks)<len(sources)

def test_modified_text_pages_or_missing_sources_are_rejected():
    sources,labels=fixtures();chunks,_,_=make_chunks(sources,labels,lambda s:len(s.split()))
    for mutation in ['text','pages','missing']:
        changed=copy.deepcopy(chunks)
        if mutation=='text':changed[0]['text']='X'+changed[0]['text'][1:]
        elif mutation=='pages':changed[0]['pages']=[999]
        else:changed=changed[1:]
        with pytest.raises(ValueError):validate_derived(changed,sources)

def test_vector_filter_uses_unambiguous_source_alias_and_keeps_review_filter():
    from app import Knowledge
    r=StructuredRetriever(Knowledge([],'v',False,.55),{'SCC':'DISEASE A','BCC':'DISEASE B'})
    assert r.query_filter('SCC là gì?')['must'][-1]['key']=='provenance.disease'
    assert len(r.query_filter('SCC và BCC khác nhau thế nào?')['must'])==2

def test_long_section_uses_library_splitting_and_maps_every_fragment():
    sources,labels=fixtures();sources[3]['text']='Một câu mô tả rất dài trong nguồn. '*50
    chunks,_,_=make_chunks(sources,labels,lambda s:len(s.split()),target=64)
    assert validate_derived(chunks,sources)
    assert sum(c['provenance']['parent_id']==chunks[0]['provenance']['parent_id'] for c in chunks)>1

def test_short_disease_heading_is_not_inherited_from_previous_disease():
    sources,labels=fixtures();sources[12]['text']='U MỀM LÂY'
    chunks,_,_=make_chunks(sources,labels,lambda s:len(s.split()))
    assert chunks[-1]['provenance']['disease']=='U MỀM LÂY'

def test_split_table_fragments_inherit_original_column_header():
    sources,labels=fixtures()
    header='| Tiêu chí | Nội dung |\n|---|---|\n| Một | Dữ liệu nguồn |'
    sources[-2]['text']=header;sources[-2]['provenance']['block_id']=100;labels[100]='table'
    sources[-1]['text']='| Hai | Dữ liệu nguồn tiếp theo |';sources[-1]['provenance']['block_id']=100
    chunks,_,_=make_chunks(sources,labels,lambda s:len(s.split()))
    assert validate_derived(chunks,sources)
    assert '| Tiêu chí | Nội dung |' in chunks[-1]['title']
    assert chunks[-1]['provenance']['table_context'][0]['source_id']==sources[-2]['id']

def test_small_uppercase_table_organ_label_is_not_a_new_disease():
    sources,labels=fixtures();sources[12]['text']='THẬN **'
    labels[12]={'label':'section_header','height':8.38}
    chunks,_,_=make_chunks(sources,labels,lambda s:len(s.split()))
    assert chunks[-1]['provenance']['disease']=='UNG THƯ BIỂU MÔ TẾ BÀO VẢY'
