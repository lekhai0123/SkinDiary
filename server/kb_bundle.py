"""Immutable multi-document releases; creating one never carries QA approval forward."""
from uuid import uuid4
from psycopg.types.json import Jsonb
from kb_pipeline import digest, MODEL, REVISION
from kb_release import build_candidate


def create_bundle(store,title,versions,user):
    title=title.strip()
    if not 3<=len(title)<=200 or not 1<=len(versions)<=100 or len(versions)!=len(set(versions)):
        raise ValueError('Đặt tên từ 3–200 ký tự và chọn 1–100 tài liệu không lặp.')
    identifier='kb-'+uuid4().hex
    with store.connect() as db:
        sources=[]
        for version in sorted(versions):
            row=db.execute('SELECT * FROM phien_ban_kho_kien_thuc WHERE ma_phien_ban=%s FOR UPDATE',(version,)).fetchone()
            if not row or row['da_thu_hoi']: raise ValueError('Tài liệu không tồn tại hoặc đã thu hồi.')
            if db.execute('SELECT 1 FROM ban_phat_hanh_kien_thuc WHERE ma_phien_ban=%s',(version,)).fetchone():
                raise ValueError('Chỉ chọn phiên bản tài liệu PDF, không chọn bản phát hành khác.')
            if not db.execute("SELECT 1 FROM tac_vu_nhap_tai_lieu WHERE ma_phien_ban=%s AND trang_thai='da_duyet'",(version,)).fetchone():
                raise ValueError('Tài liệu chưa được duyệt từ PDF nguồn.')
            _,manifest=build_candidate(db,version)
            if (manifest['embedding_model'],manifest['embedding_revision'],manifest['embedding_dim']) != (MODEL,REVISION,1024):
                raise ValueError('Tài liệu không cùng hợp đồng BGE-M3.')
            sources.append({'version':version,'kb_sha256':manifest['kb_sha256']})
        db.execute('''INSERT INTO phien_ban_kho_kien_thuc(ma_phien_ban,ma_bam_nguon,mo_hinh_nhung,
          phien_ban_mo_hinh_nhung,so_chieu,cau_hinh_chia_doan) VALUES (%s,%s,%s,%s,1024,%s)''',
          (identifier,digest(sources),MODEL,REVISION,Jsonb({'type':'immutable_document_bundle','member_count':len(sources)})))
        db.execute('INSERT INTO ban_phat_hanh_kien_thuc(ma_phien_ban,ten_ban_phat_hanh,nguoi_tao) VALUES (%s,%s,%s)',(identifier,title,user))
        for source in sources:
            db.execute('INSERT INTO tai_lieu_trong_ban_phat_hanh VALUES (%s,%s,%s)',(identifier,source['version'],source['kb_sha256']))
        build_candidate(db,identifier)
        store.audit(db,user,'tao_ban_phat_hanh',None,{'version':identifier,'title':title,'members':sources})
    return identifier
