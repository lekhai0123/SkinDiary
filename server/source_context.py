"""Derived heading context from canonical document chunks; never edits source text.

This conservative heuristic is a report experiment, not verified PDF hierarchy.
Each inherited heading points to its original chunk so it can be inspected.
"""
import re

GENERIC = {'ĐẠI CƯƠNG','CHẨN ĐOÁN','ĐIỀU TRỊ','PHÒNG BỆNH','NGUYÊN NHÂN',
           'TÀI LIỆU THAM KHẢO','BỘ Y TẾ','MỤC LỤC','DỊCH TỄ','TRIỆU CHỨNG'}


def heading_text(text):
    text=text.strip()
    core=text.split('(')[0].strip()
    if not 4<=len(text)<=160 or not core.isupper() or re.search(r'\d|[|;.!?:]',core):
        return None
    if core in GENERIC or core.startswith(('BẢNG ','CHƯƠNG ','HƯỚNG DẪN ')):
        return None
    return text


def enrich_context(chunks):
    contexts={};current={}
    for chunk in sorted(chunks,key=lambda c:(c.ma_tai_lieu or '',c.chi_so_muc if c.chi_so_muc is not None else -1)):
        if chunk.chi_so_muc is None or not chunk.ma_tai_lieu:
            continue
        document=chunk.ma_tai_lieu
        text=chunk.text.strip()
        if re.match(r'(?i)^chương\s+\d+',text):
            current.pop(document,None)
        candidate=heading_text(text)
        if candidate:
            current[document]=chunk
        parent=current.get(document)
        if parent and parent.id!=chunk.id:
            contexts[chunk.id]=parent
    enriched=[]
    for chunk in chunks:
        parent=contexts.get(chunk.id)
        if parent:
            enriched.append(chunk.model_copy(update={
                'title':chunk.title+' · Mục nguồn: '+parent.text.strip(),
                'provenance':(chunk.provenance or {})|{'context_heading':{
                    'id':parent.id,'text':parent.text,'pages':parent.pages,
                    'method':'inherited_uppercase_heading_experimental'}}}))
        else:
            enriched.append(chunk)
    return enriched
