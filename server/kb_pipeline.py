"""Build source-preserving draft chunks. This command never approves or publishes KB."""
import argparse
import hashlib
import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

MODEL='BAAI/bge-m3'
REVISION='5617a9f61b028005a4858fdac845db406aefb181'
SECTIONS={'overview','symptoms','prevention','when_to_seek_care'}

def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).hexdigest()

def chia_doan(text,title,count_tokens,target=384,overlap=1):
    """Group complete sentences, retain exact offsets; never cross a source section."""
    if not 32<=target<=1024 or overlap not in (0,1):
        raise ValueError('Target must be 32..1024 tokens; overlap is 0 or 1 sentence')
    spans=[]
    for paragraph in re.finditer(r'[^\n]+',text):
        for sentence in re.finditer(r'[^.!?]+(?:[.!?]+(?=\s|$)|$)',paragraph.group()):
            start=paragraph.start()+sentence.start();end=paragraph.start()+sentence.end()
            while start<end and text[start].isspace():start+=1
            while end>start and text[end-1].isspace():end-=1
            if end>start:spans.append((start,end))
    result=[];i=0
    while i<len(spans):
        start=spans[i][0];j=i
        while j<len(spans):
            end=spans[j][1];body=text[start:end]
            if count_tokens(title+'\n'+body)>target or len(body)>4000:break
            j+=1
        if j==i:
            raise ValueError('A sentence exceeds the token/character budget; edit the source instead of silently truncating')
        end=spans[j-1][1];body=text[start:end]
        if len(body)<10:raise ValueError('A chunk is shorter than the API minimum of 10 characters')
        result.append((start,end,body,count_tokens(title+'\n'+body)))
        next_i=j-1 if overlap and j-i>1 and j<len(spans) else j
        # Drop overlap if it would prevent progress with the next complete sentence.
        if next_i<j and (count_tokens(title+'\n'+text[spans[next_i][0]:spans[j][1]])>target or len(text[spans[next_i][0]:spans[j][1]])>4000):next_i=j
        i=next_i
    if not result:raise ValueError('Empty section')
    return result

def tao_chunks(documents,count_tokens,target=384,overlap=1):
    chunks=[];seen=set()
    for doc in documents:
        identifier=doc['ma_tai_lieu']
        if identifier in seen:raise ValueError('Duplicate document id: '+identifier)
        seen.add(identifier)
        url=urlparse(doc['duong_dan_nguon'])
        if url.scheme!='https' or not url.hostname:raise ValueError('Source must be HTTPS')
        date.fromisoformat(doc['ngay_truy_cap'])
        if doc.get('da_duyet',False):raise ValueError('Draft builder does not accept approval flags; use a separate review process')
        if not doc['muc']:raise ValueError('Document has no sections')
        doc_hash=digest(doc)
        for section_index,section in enumerate(doc['muc']):
            if section['loai'] not in SECTIONS:raise ValueError('Unknown section type')
            title=doc['tieu_de']+' · '+section['tieu_de']
            for start,end,body,tokens in chia_doan(section['noi_dung'],title,count_tokens,target,overlap):
                chunk_id=identifier+'-'+digest([doc_hash,section_index,start,end])[:16]
                chunks.append({'id':chunk_id,'class_id':doc['ma_lop'],'title':title,'text':body,
                    'section':section['loai'],'source_url':doc['duong_dan_nguon'],
                    'verified':False,'reviewed_by':None,'reviewed_on':None,
                    'ma_tai_lieu':identifier,'ma_bam_tai_lieu':doc_hash,'chi_so_muc':section_index,
                    'dau_van_ban':start,'cuoi_van_ban':end,'so_token':tokens,
                    'ngay_truy_cap':doc['ngay_truy_cap'],'don_vi_xuat_ban':doc['don_vi_xuat_ban'],
                    'loai_noi_dung':doc['loai_noi_dung']})
    return chunks

def build(source,output,count_tokens,target=384,overlap=1):
    documents=json.loads(source.read_text(encoding='utf-8'))
    chunks=tao_chunks(documents,count_tokens,target,overlap)
    version='draft-'+digest([documents,target,overlap,REVISION])[:16]
    output.mkdir(parents=True,exist_ok=True)
    (output/'kb.jsonl').write_text(''.join(json.dumps(c,ensure_ascii=False)+'\n' for c in chunks),encoding='utf-8')
    manifest={'version':version,'qa_validated':False,'retrieval_threshold':None,
        'embedding_model':MODEL,'embedding_dim':1024,'embedding_revision':REVISION,
        'chunking':{'target_tokens':target,'overlap_sentences':overlap,'max_service_tokens':1024},
        'source_sha256':digest(documents),'document_count':len(documents),'chunk_count':len(chunks)}
    (output/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    report=['# KB bản nháp — chưa duyệt','',f"{len(documents)} tài liệu; {len(chunks)} đoạn; version `{version}`.",'',
        'Không được dùng làm bằng chứng y khoa trước khi kiểm duyệt nội dung/ánh xạ và QA retrieval.','',
        '| Lớp | Tài liệu | Đoạn | Token lớn nhất | Nguồn |','|---|---|---|---|---|']
    for doc in documents:
        selected=[c for c in chunks if c['ma_tai_lieu']==doc['ma_tai_lieu']]
        report.append(f"| {doc['ma_lop']} | {doc['tieu_de']} | {len(selected)} | {max(c['so_token'] for c in selected)} | [Nguồn]({doc['duong_dan_nguon']}) |")
    (output/'BAO_CAO.md').write_text('\n'.join(report)+'\n',encoding='utf-8')
    return manifest

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,default=Path('kb/ban_thao/tai_lieu.json'))
    parser.add_argument('--output',type=Path,default=Path('kb/ban_thao/build'))
    parser.add_argument('--target-tokens',type=int,default=384)
    parser.add_argument('--overlap-sentences',type=int,default=1)
    args=parser.parse_args()
    from transformers import AutoTokenizer
    tokenizer=AutoTokenizer.from_pretrained(MODEL,revision=REVISION,local_files_only=True)
    count=lambda text:len(tokenizer.encode(text,add_special_tokens=True))
    print(json.dumps(build(args.source,args.output,count,args.target_tokens,args.overlap_sentences),ensure_ascii=False,indent=2))
