from test_app import CHUNK
from section_retrieval import expand_sections,section_list_chunks
from reranking import retrieval_config
from vector_store import QdrantKnowledge
from types import SimpleNamespace
import asyncio

def chunk(identifier,text,order,parent='disease',pages=None):
    return CHUNK.model_copy(update={'id':identifier,'text':text,'ma_tai_lieu':'doc','chi_so_muc':order,'pages':pages or [315],
        'provenance':{'context_heading':{'id':'d','text':parent}}})

def sources():
    name='UNG THƯ BIỂU MÔ TẾ BÀO VẢY'
    return [chunk('d',name,1,name),chunk('alias','(Squamous cell carcinoma - SCC)',2,name),
            chunk('h','2.1.1. Tổn thương tiền ung thư',3,name),
            chunk('one','Dày sừng ánh sáng: đoạn mô tả tổn thương trong nguồn.',4,name),
            chunk('two','Bạch sản miệng: đoạn mô tả tổn thương trong nguồn.',5,name),
            chunk('three','Hồng sản Queyrat: đoạn mô tả tổn thương trong nguồn.',6,name),
            chunk('next','2.1.2. Ung thư tại chỗ',7,name),
            chunk('other','Bệnh Bowen: đoạn mô tả thuộc mục tiếp theo của nguồn.',8,name),
            chunk('wrong','Tiền ung thư và ung thư da: danh sách của bệnh khác.',9,'BỆNH KHÁC')]

def test_expands_source_section_without_crossing_next_subsection():
    rows=sources()
    result=expand_sections([(rows[-1],.8),(rows[2],.7)],rows,.55,'tiền ung thư của SCC')
    assert [c.id for c in result]==['one','two','three','h']
    assert result[0].text==rows[3].text
    assert result[0].provenance['context_subheading']['id']=='h'

def test_stops_at_gap_document_or_disease_boundary():
    for update in [{'chi_so_muc':50},{'ma_tai_lieu':'other'},{'provenance':{'context_heading':{'text':'KHÁC'}}}]:
        rows=sources();rows[4]=rows[4].model_copy(update=update)
        result=expand_sections([(rows[2],.7)],rows,.55,'tiền ung thư của SCC')
        assert 'two' not in [c.id for c in result] and 'three' not in [c.id for c in result]

def test_under_threshold_header_does_not_expand():
    rows=sources()
    assert expand_sections([(rows[2],.54)],rows,.55,'SCC')==[]

def test_list_question_uses_verified_parent_alias_and_contiguous_siblings():
    rows=sources()
    result=section_list_chunks('Các tổn thương tiền ung thư của SCC gồm những gì?',rows)
    assert [c.id for c in result]==['one','two','three']
    assert section_list_chunks('SCC là gì?',rows)==[]

def test_qdrant_rank_returns_all_verified_list_items_without_gpu_call():
    rows=sources()
    kb=SimpleNamespace(chunks=rows,embedding_model='BAAI/bge-m3',embedding_dim=1024,
                       version='fixture',retrieval_config=retrieval_config('rerank'))
    ranking=asyncio.run(QdrantKnowledge(kb).rank('Các tổn thương tiền ung thư của SCC gồm những gì?'))
    assert [c.id for c,_ in ranking]==['one','two','three']
    assert [score for _,score in ranking]==[1.0,1.0,1.0]
