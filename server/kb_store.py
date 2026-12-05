"""Persist draft KB in PostgreSQL. Does not publish to production Qdrant/API."""
import hashlib,json,os
from pathlib import Path
import psycopg
from psycopg.types.json import Jsonb
from dotenv import load_dotenv
from kb_pipeline import digest

ROOT=Path(__file__).parent

def luu_ban_thao(connection,directory):
    manifest=json.loads((directory/'build/manifest.json').read_text(encoding='utf-8'))
    docs=json.loads((directory/'tai_lieu.json').read_text(encoding='utf-8'))
    catalog=json.loads((directory/'danh_muc_lop.json').read_text(encoding='utf-8'))['cac_lop']
    chunks=[json.loads(line) for line in (directory/'build/kb.jsonl').read_text(encoding='utf-8').splitlines() if line]
    if manifest['qa_validated'] or any(d['da_duyet'] for d in docs) or any(c['verified'] for c in chunks):
        raise ValueError('This importer accepts drafts only')
    if manifest['source_sha256']!=digest(docs):raise ValueError('Source changed; rebuild before import')
    for chunk in chunks:
        doc=next(d for d in docs if d['ma_tai_lieu']==chunk['ma_tai_lieu'])
        section=doc['muc'][chunk['chi_so_muc']]['noi_dung']
        if digest(doc)!=chunk['ma_bam_tai_lieu'] or section[chunk['dau_van_ban']:chunk['cuoi_van_ban']]!=chunk['text']:
            raise ValueError('Chunk provenance mismatch')
    connection.execute((ROOT/'kb/schema.sql').read_text(encoding='utf-8'))
    for label in catalog:
        connection.execute('INSERT INTO benh VALUES (%s,%s,%s,%s,FALSE) ON CONFLICT (ma_benh) DO NOTHING',
            (label['ma_lop'],label['ten_lop_nghien_cuu'],label['ten_goi_ban_thao'],label['chi_so_lop_nghien_cuu']))
    version=manifest['version']
    connection.execute('INSERT INTO phien_ban_kho_kien_thuc(ma_phien_ban,ma_bam_nguon,mo_hinh_nhung,phien_ban_mo_hinh_nhung,so_chieu,cau_hinh_chia_doan) VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',
        (version,manifest['source_sha256'],manifest['embedding_model'],manifest['embedding_revision'],manifest['embedding_dim'],Jsonb(manifest['chunking'])))
    for doc in docs:
        source=hashlib.sha256(doc['duong_dan_nguon'].encode()).hexdigest()
        connection.execute('INSERT INTO nguon_tham_khao VALUES (%s,%s,%s) ON CONFLICT DO NOTHING',(source,doc['duong_dan_nguon'],doc['don_vi_xuat_ban']))
        connection.execute('INSERT INTO tai_lieu VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',
            (doc['ma_tai_lieu'],version,doc['ma_lop'],source,doc['tieu_de'],doc['ngay_truy_cap'],doc['loai_noi_dung'],Jsonb(doc),digest(doc)))
    for chunk in chunks:
        connection.execute('INSERT INTO doan_kien_thuc(ma_doan,ma_phien_ban,ma_tai_lieu,tieu_de,noi_dung,loai_muc,chi_so_muc,dau_van_ban,cuoi_van_ban,so_token) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',
            (chunk['id'],version,chunk['ma_tai_lieu'],chunk['title'],chunk['text'],chunk['section'],chunk['chi_so_muc'],chunk['dau_van_ban'],chunk['cuoi_van_ban'],chunk['so_token']))
    return version,len(docs),len(chunks)

if __name__=='__main__':
    load_dotenv(ROOT/'.env')
    with psycopg.connect(os.environ['DATABASE_URL']) as connection:
        print(luu_ban_thao(connection,ROOT/'kb/ban_thao'))
