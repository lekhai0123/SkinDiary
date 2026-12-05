from types import SimpleNamespace as C
from source_aliases import aliases_from_sources,expand_question

def pair(name='UNG THƯ BIỂU MÔ TẾ BÀO VẢY',alias='SCC',english='Squamous cell carcinoma',prefix='a'):
    return [C(id=prefix+'1',text=name,verified=True,ma_tai_lieu='doc',chi_so_muc=1,pages=[315],provenance={}),
            C(id=prefix+'2',text=f'({english} - {alias})',verified=True,ma_tai_lieu='doc',chi_so_muc=2,pages=[315],provenance={'context_heading':{'id':prefix+'1'}})]

def test_expand_source_alias_case_insensitive_not_substring():
    chunks=pair()
    assert expand_question('Bệnh scc là gì? PSCC',chunks)=='Bệnh UNG THƯ BIỂU MÔ TẾ BÀO VẢY là gì? PSCC'

def test_expand_adjacent_source_alias_when_parser_omits_context_heading():
    chunks=pair()
    chunks[1].provenance={}
    assert expand_question('Tổn thương tiền ung thư của SCC?',chunks)=='Tổn thương tiền ung thư của UNG THƯ BIỂU MÔ TẾ BÀO VẢY?'

def test_ambiguous_alias_unchanged():
    chunks=pair()+pair(name='MỘT NGHĨA KHÁC CỦA TỪ',prefix='b')
    assert expand_question('SCC',chunks)=='SCC'

def test_must_be_adjacent_same_page_reviewed_and_initials_match():
    for field,value in [('chi_so_muc',5),('pages',[316]),('verified',False),('text','(Unrelated condition - SCC)'),('ma_tai_lieu','other')]:
        chunks=pair();setattr(chunks[1],field,value)
        assert aliases_from_sources(chunks)=={}

def test_not_a_hardcoded_scc_fix():
    chunks=pair(name='UNG THƯ BIỂU MÔ TẾ BÀO ĐÁY',alias='BCC',english='Basal cell carcinoma')
    assert 'TẾ BÀO ĐÁY' in expand_question('BCC là gì?',chunks)
