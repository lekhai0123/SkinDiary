"""Export reviewed PostgreSQL content for QA. Never turns QA on automatically."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from dotenv import load_dotenv
from admin_store import AdminStore,ROOT
from app import Chunk
from ocr.parse_pdf import validate_source

def build_candidate(db, version, allow_revoked=False):
    manifest_row = db.execute('SELECT * FROM phien_ban_kho_kien_thuc WHERE ma_phien_ban=%s',(version,)).fetchone()
    if not manifest_row: raise ValueError('Không tìm thấy phiên bản.')
    if manifest_row.get('da_thu_hoi') and not allow_revoked: raise ValueError('Phiên bản đã thu hồi.')
    bundle=db.execute('SELECT * FROM ban_phat_hanh_kien_thuc WHERE ma_phien_ban=%s',(version,)).fetchone()
    if bundle:
        members=db.execute('SELECT * FROM tai_lieu_trong_ban_phat_hanh WHERE ma_ban_phat_hanh=%s ORDER BY ma_phien_ban_tai_lieu',(version,)).fetchall()
        if not members: raise ValueError('Bản phát hành không có tài liệu.')
        chunks=[];sources=[];seen=set();evidence_seen=set()
        for member in members:
            identifier=member['ma_phien_ban_tai_lieu']
            if db.execute('SELECT 1 FROM ban_phat_hanh_kien_thuc WHERE ma_phien_ban=%s',(identifier,)).fetchone():
                raise ValueError('Không lồng bản phát hành vào bản phát hành khác.')
            body,manifest=build_candidate(db,identifier)
            if manifest['kb_sha256']!=member['ma_bam_kb']:
                raise ValueError('Tài liệu thành viên đã thay đổi; tạo bản phát hành mới.')
            if (manifest['embedding_model'],manifest['embedding_revision'],manifest['embedding_dim']) != (
                    manifest_row['mo_hinh_nhung'],manifest_row['phien_ban_mo_hinh_nhung'],manifest_row['so_chieu']):
                raise ValueError('Các tài liệu không cùng hợp đồng embedding.')
            for line in body.splitlines():
                chunk=json.loads(line)
                if chunk['id'] in seen: raise ValueError('Bản phát hành có mã đoạn trùng.')
                location=chunk['provenance']
                evidence=json.dumps([chunk['class_id'],chunk['section'],str(chunk['source_url']),
                    location['pdf_sha256'],location['block_id'],location['start'],location['end'],chunk['text']],ensure_ascii=False)
                if evidence in evidence_seen: raise ValueError('Các tài liệu có đoạn nguồn trùng nhau. Chọn một phiên bản chứa đoạn này.')
                evidence_seen.add(evidence)
                seen.add(chunk['id']);chunks.append(chunk)
            sources.append({'version':identifier,'kb_sha256':member['ma_bam_kb']})
        from kb_pipeline import digest
        if digest(sources)!=manifest_row['ma_bam_nguon']: raise ValueError('Danh sách tài liệu đã thay đổi.')
        chunks.sort(key=lambda c:c['id'])
        body='\n'.join(json.dumps(c,ensure_ascii=False,sort_keys=True) for c in chunks)+'\n'
        return body, {'version':version,'qa_validated':False,'retrieval_threshold':None,
            'embedding_model':manifest_row['mo_hinh_nhung'],'embedding_revision':manifest_row['phien_ban_mo_hinh_nhung'],
            'embedding_dim':manifest_row['so_chieu'],'kb_sha256':hashlib.sha256(body.encode()).hexdigest(),
            'source_sha256':manifest_row['ma_bam_nguon'],'chunk_count':len(chunks),'members':sources,
            'title':bundle['ten_ban_phat_hanh'],'status':'reviewed_candidate_awaiting_retrieval_qa'}
    rows = db.execute('SELECT d.*,t.ma_benh,t.loai_noi_dung,t.ma_bam_noi_dung,n.duong_dan FROM doan_kien_thuc d JOIN tai_lieu t USING(ma_tai_lieu,ma_phien_ban) JOIN nguon_tham_khao n USING(ma_nguon) WHERE d.ma_phien_ban=%s ORDER BY d.ma_doan',(version,)).fetchall()
    if not rows or any(not r['da_duyet'] for r in rows): raise ValueError('Phiên bản còn đoạn chưa duyệt hoặc không có nội dung.')
    from kb_pipeline import digest
    # Fetch and hash each document once, rather than repeating its entire corpus
    # for every joined chunk (quadratic memory and hashing for large PDFs).
    documents={r['ma_tai_lieu']:r['noi_dung'] for r in db.execute('SELECT ma_tai_lieu,noi_dung FROM tai_lieu WHERE ma_phien_ban=%s',(version,)).fetchall()}
    document_hashes={identifier:digest(doc) for identifier,doc in documents.items()}
    chunks = []
    for row in rows:
        if row['loai_noi_dung']!='tai_lieu_y_hoc_chinh_thuc' or not row['vi_tri_nguon']:
            raise ValueError('Chỉ xuất tài liệu chính thức có provenance trang.')
        document = documents[row['ma_tai_lieu']];row['tai_lieu']=document; source = document['nguon']; validate_source(source)
        from kb_pipeline import digest
        if document_hashes[row['ma_tai_lieu']]!=row['ma_bam_noi_dung']:
            raise ValueError('Hash tài liệu thay đổi sau khi duyệt.')
        part = document['muc'][row['chi_so_muc']]['noi_dung']
        if part[row['dau_van_ban']:row['cuoi_van_ban']]!=row['noi_dung']:
            raise ValueError('Nội dung đoạn không khớp tài liệu đã duyệt.')
        location = row['vi_tri_nguon']
        correction=location.get('correction')
        if location.get('page_recovery')!=document['muc'][row['chi_so_muc']].get('page_recovery'):
            raise ValueError('Nguồn trang phục hồi không khớp snapshot.')
        document_correction=document['muc'][row['chi_so_muc']].get('correction')
        if correction or document_correction:
            if correction!=document_correction or not correction or correction.get('corrected_text')!=row['noi_dung'] or digest({k:v for k,v in correction.items() if k!='sha256'})!=correction.get('sha256'):
                raise ValueError('Bản sửa OCR không khớp lịch sử nguồn.')
        if location['source']!=source or location['pdf_sha256']!=document['ma_bam_pdf']:
            raise ValueError('Nguồn trích dẫn không khớp PDF đã duyệt.')
        chunk = Chunk(id=row['ma_doan'],class_id=row['ma_benh'],title=row['tieu_de'],text=row['noi_dung'],
            section=row['loai_muc'],source_url=source['url'],verified=True,
            reviewed_by=row['nguoi_duyet'],reviewed_on=row['ngay_duyet'].isoformat(),
            ma_tai_lieu=row['ma_tai_lieu'],ma_bam_tai_lieu=row['ma_bam_noi_dung'],
            chi_so_muc=row['chi_so_muc'],dau_van_ban=row['dau_van_ban'],cuoi_van_ban=row['cuoi_van_ban'],so_token=row['so_token'],
            publisher=source['don_vi_phat_hanh'],publication_year=source.get('nam'),document_version=source.get('phien_ban'),
            pages=sorted({p['page_no'] for p in location['pages']}),provenance=location,
            ngay_truy_cap=source['ngay_truy_cap'],loai_noi_dung=row['loai_noi_dung'])
        chunks.append(chunk.model_dump(mode='json'))
    body = '\n'.join(json.dumps(c,ensure_ascii=False,sort_keys=True) for c in chunks)+'\n'
    manifest = {'version':version,'qa_validated':False,'retrieval_threshold':None,
        'embedding_model':manifest_row['mo_hinh_nhung'],'embedding_revision':manifest_row['phien_ban_mo_hinh_nhung'],
        'embedding_dim':manifest_row['so_chieu'],'kb_sha256':hashlib.sha256(body.encode()).hexdigest(),
        'source_sha256':manifest_row['ma_bam_nguon'],'chunk_count':len(chunks),
        'status':'reviewed_candidate_awaiting_retrieval_qa',
        'source_scope':[{'document_id':identifier,'pdf_sha256':doc['ma_bam_pdf'],
                         'page_decisions':doc.get('quyet_dinh_trang',[])}
                        for identifier,doc in {r['ma_tai_lieu']:r['tai_lieu'] for r in rows}.items()]}
    return body, manifest

if __name__=='__main__':
    args = argparse.ArgumentParser(); args.add_argument('version'); args.add_argument('--output',type=Path,required=True); flags=args.parse_args()
    load_dotenv(ROOT/'.env'); store=AdminStore(os.environ['DATABASE_URL'])
    with store.connect() as db: body,manifest=build_candidate(db,flags.version)
    flags.output.mkdir(parents=True,exist_ok=True)
    (flags.output/'kb.jsonl').write_bytes(body.encode())
    (flags.output/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'version':flags.version,'chunks':manifest['chunk_count'],'qa_validated':False,'output':str(flags.output)},ensure_ascii=False))
