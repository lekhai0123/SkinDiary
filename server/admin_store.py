"""PostgreSQL administration and immutable source-bound review workflow."""
import hashlib
import hmac
import json
from pathlib import Path
import secrets
from datetime import date
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from kb_pipeline import digest, MODEL, REVISION, SECTIONS
from schema_migrations import migrate

ROOT = Path(__file__).resolve().parent

def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    value = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 600000).hex()
    return salt + ':' + value

def verify_password(password, stored):
    try: return hmac.compare_digest(password_hash(password, stored.split(':')[0]), stored)
    except (ValueError, TypeError): return False

class AdminStore:
    def __init__(self, dsn): self.dsn = dsn
    def connect(self): return psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=5)
    def initialize(self):
        with self.connect() as db:
            migrate(db)
    def audit(self, db, user, action, job, details):
        db.execute('INSERT INTO nhat_ky_quan_tri(nguoi_thuc_hien,hanh_dong,ma_tac_vu,chi_tiet) VALUES (%s,%s,%s,%s)',
                   (user,action,job,Jsonb(details)))
    def login(self, name, password):
        with self.connect() as db:
            user = db.execute('SELECT * FROM quan_tri_vien WHERE ten_dang_nhap=%s AND dang_hoat_dong',(name,)).fetchone()
            # Run the same expensive KDF even for an unknown account.
            stored = user['bam_mat_khau'] if user else '00'*16+':'+'00'*32
            if not verify_password(password, stored): return None
            token = secrets.token_urlsafe(48); csrf = secrets.token_urlsafe(32)
            db.execute('DELETE FROM phien_quan_tri WHERE het_han < now()')
            db.execute("INSERT INTO phien_quan_tri VALUES (%s,%s,%s,now()+interval '8 hours')",
                       (hashlib.sha256(token.encode()).hexdigest(),name,csrf))
            self.audit(db,name,'dang_nhap',None,{})
            return token, csrf
    def session(self, token):
        if not token or len(token)>200: return None
        with self.connect() as db:
            return db.execute('SELECT p.* FROM phien_quan_tri p JOIN quan_tri_vien q USING(ten_dang_nhap) WHERE bam_phien=%s AND het_han>now() AND q.dang_hoat_dong',
                (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
    def job(self, identifier):
        with self.connect() as db:
            return db.execute('SELECT * FROM tac_vu_nhap_tai_lieu WHERE ma_tac_vu=%s',(identifier,)).fetchone()
    def edits(self, identifier, report_hash):
        with self.connect() as db:
            return db.execute('SELECT chi_so_doan,noi_dung_sua,so_token,ly_do FROM chinh_sua_doan_nhap WHERE ma_tac_vu=%s AND ma_bam_ket_qua=%s ORDER BY chi_so_doan',(identifier,report_hash)).fetchall()
    def edit(self, identifier, user, report_hash, index, text, reason, tokens, correction_hash=None):
        with self.connect() as db:
            job=db.execute('SELECT * FROM tac_vu_nhap_tai_lieu WHERE ma_tac_vu=%s FOR UPDATE',(identifier,)).fetchone()
            if not job or job['trang_thai'] not in ('cho_duyet','can_kiem_tra'):
                raise ValueError('Chỉ sửa tài liệu chưa tạo bản nháp.')
            report=job['ket_qua']
            current_edits=db.execute('SELECT chi_so_doan,noi_dung_sua,so_token,ly_do FROM chinh_sua_doan_nhap WHERE ma_tac_vu=%s AND ma_bam_ket_qua=%s ORDER BY chi_so_doan',(identifier,report_hash)).fetchall()
            if correction_hash!=digest(current_edits) and (current_edits or correction_hash is not None):
                raise ValueError('Bản sửa đã thay đổi ở phiên khác; tải lại trước khi lưu.')
            if report_hash!=job['ma_bam_ket_qua'] or digest(report)!=report_hash or not 0<=index<len(report['chunks']):
                raise ValueError('Kết quả đã thay đổi; tải lại tài liệu trước khi sửa.')
            original=report['chunks'][index]['text']
            if text is None or text==original:
                db.execute('DELETE FROM chinh_sua_doan_nhap WHERE ma_tac_vu=%s AND ma_bam_ket_qua=%s AND chi_so_doan=%s',(identifier,report_hash,index))
                self.audit(db,user,'khoi_phuc_doan_goc',identifier,{'index':index,'report_hash':report_hash})
                return
            if not text.strip() or len(text)>4000 or not 1<=tokens<=min(1024,report['settings'].get('target',1024)) or len(reason.strip())<5:
                raise ValueError('Bản sửa cần có nội dung, tối đa 4000 ký tự, đúng ngân sách token và lý do sửa.')
            db.execute('''INSERT INTO chinh_sua_doan_nhap(ma_tac_vu,ma_bam_ket_qua,chi_so_doan,noi_dung_goc,noi_dung_sua,so_token,ly_do,nguoi_sua)
              VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(ma_tac_vu,ma_bam_ket_qua,chi_so_doan) DO UPDATE SET
              noi_dung_sua=EXCLUDED.noi_dung_sua,so_token=EXCLUDED.so_token,ly_do=EXCLUDED.ly_do,nguoi_sua=EXCLUDED.nguoi_sua,ngay_sua=now()''',
              (identifier,report_hash,index,original,text,tokens,reason,user))
            self.audit(db,user,'sua_loi_trich_xuat',identifier,{'index':index,'report_hash':report_hash,'original':original,'corrected':text,'reason':reason,'tokens':tokens})
    def review(self, identifier, user, report_hash, choices, official, checked, note, purpose='library', correction_hash=None,preparation_hash=None,selection_hash=None):
        if not official or not checked or len(note.strip())<10:
            raise ValueError('Cần xác nhận nguồn chính thức, đối chiếu PDF và ghi nhận nội dung kiểm tra.')
        if purpose not in ('rag','library'): raise ValueError('Mục đích sử dụng không hợp lệ.')
        limit=20000 if purpose=='rag' else 1000
        if not choices or len(choices)>limit: raise ValueError(f'Chọn từ 1 đến {limit} đoạn.')
        with self.connect() as db:
            job = db.execute('SELECT * FROM tac_vu_nhap_tai_lieu WHERE ma_tac_vu=%s FOR UPDATE',(identifier,)).fetchone()
            if not job or job['trang_thai'] not in ('cho_duyet','can_kiem_tra'):
                raise ValueError('Tác vụ chưa sẵn sàng hoặc đã được xử lý.')
            report = job['ket_qua']
            if report_hash != job['ma_bam_ket_qua'] or digest(report) != report_hash:
                raise ValueError('Kết quả đã thay đổi; tải lại trước khi duyệt.')
            from page_review import decisions,effective_report,selection
            page_decisions=decisions(db,job)
            if preparation_hash!=digest(page_decisions) and (page_decisions or preparation_hash is not None):raise ValueError('Quyết định trang đã thay đổi; tải lại trước khi tạo bản nháp.')
            if selection_hash is not None and selection_hash!=digest(selection(db,job)):raise ValueError('Lựa chọn đã thay đổi; tải lại trước khi tạo bản nháp.')
            original_count=len(report['chunks']);report=effective_report(report,page_decisions)
            if report.get('issues') or report.get('empty_pages_requiring_review'):
                raise ValueError('Còn bảng/trang chưa trích xuất đầy đủ. Hãy nhập bản PDF có text gốc hoặc từ chối tài liệu này.')
            catalog = {b['ma_benh']:b for b in db.execute('SELECT * FROM benh').fetchall()}
            selected = []; seen = set(); blocks = {b['id']:b for b in report['blocks']}
            edits={r['chi_so_doan']:r for r in db.execute('SELECT * FROM chinh_sua_doan_nhap WHERE ma_tac_vu=%s AND ma_bam_ket_qua=%s',(identifier,report_hash)).fetchall()}
            public_edits=[{k:edits[i][k] for k in ('chi_so_doan','noi_dung_sua','so_token','ly_do')} for i in sorted(edits)]
            if correction_hash!=digest(public_edits) and (edits or correction_hash is not None):
                raise ValueError('Bản sửa đã thay đổi; tải lại và kiểm tra trước khi tạo bản nháp.')
            for choice in choices:
                index = choice['index']; disease = choice['class_id']; section = choice['section']
                metadata_valid = (disease is None and section=='general') if purpose=='rag' else (disease in catalog and section in SECTIONS)
                if index in seen or index<0 or index>=len(report['chunks']) or not metadata_valid:
                    raise ValueError('Đoạn/lớp/mục không hợp lệ hoặc bị lặp.')
                seen.add(index); c = report['chunks'][index]
                if c.get('excluded'):raise ValueError('Đoạn thuộc trang đã loại hoặc đã được thay bằng nội dung phục hồi.')
                block = blocks[c['block_id']]
                if block['text'][c['start']:c['end']] != c['text'] or (index not in edits and (not c['text'].strip() or len(c['text'])>4000)) or not 1<=c['tokens']<=1024:
                    raise ValueError('Nội dung/offset/ngân sách đoạn không hợp lệ.')
                if c['provenance'] != block['provenance'] or not c['provenance']:
                    raise ValueError('Đoạn thiếu nguồn trang hoặc nguồn đã thay đổi.')
                if index in edits and index<original_count:
                    edit=edits[index]
                    if edit['noi_dung_goc']!=c['text']:raise ValueError('Bản sửa không khớp đoạn gốc.')
                    correction={'original_text':c['text'],'corrected_text':edit['noi_dung_sua'],'reason':edit['ly_do'],'editor':edit['nguoi_sua'],'edited_on':edit['ngay_sua'].isoformat()}
                    c={**c,'text':edit['noi_dung_sua'],'tokens':edit['so_token'],'correction':{**correction,'sha256':digest(correction)}}
                selected.append((index,disease,section,c))
            version = 'pdf-'+str(identifier).replace('-','')
            db.execute('INSERT INTO phien_ban_kho_kien_thuc(ma_phien_ban,ma_bam_nguon,mo_hinh_nhung,phien_ban_mo_hinh_nhung,so_chieu,cau_hinh_chia_doan) VALUES (%s,%s,%s,%s,1024,%s)',
                (version,digest({'pdf':job['ma_bam_pdf'],'report':report_hash,'choices':choices,'pages':page_decisions,'corrections':{str(i):c.get('correction') for i,_,_,c in selected if c.get('correction')}}),MODEL,REVISION,Jsonb(report['settings'])))
            source = job['thong_tin_nguon']; source_id = hashlib.sha256(source['url'].encode()).hexdigest()
            db.execute('INSERT INTO nguon_tham_khao VALUES (%s,%s,%s) ON CONFLICT DO NOTHING',
                (source_id,source['url'],source['don_vi_phat_hanh']))
            for disease in sorted({s[1] for s in selected},key=lambda x:x or ''):
                parts = [s for s in selected if s[1]==disease]
                doc_id = version+'-'+(disease or 'rag')
                content = {'nguon':source,'ma_bam_pdf':job['ma_bam_pdf'],'ma_bam_ket_qua':report_hash,
                    'ma_tac_vu':str(identifier),'quyet_dinh_trang':[{k:v for k,v in r.items() if k!='payload'} for r in page_decisions],
                    'muc':[{'noi_dung':c['text'],'loai':section,**({'correction':c['correction']} if c.get('correction') else {}),**({'page_recovery':c['page_recovery']} if c.get('page_recovery') else {})} for _,_,section,c in parts]}
                db.execute('INSERT INTO tai_lieu VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                    (doc_id,version,disease,source_id,source['tieu_de'],source['ngay_truy_cap'],'tai_lieu_y_hoc_chinh_thuc',Jsonb(content),digest(content)))
                for n,(index,_,section,c) in enumerate(parts):
                    provenance = {'pages':c['provenance'],'block_id':c['block_id'],
                        'start':c['start'],'end':c['end'],'source':source,'pdf_sha256':job['ma_bam_pdf']}
                    if c.get('correction'):provenance['correction']=c['correction']
                    if c.get('page_recovery'):provenance['page_recovery']=c['page_recovery']
                    db.execute('INSERT INTO doan_kien_thuc(ma_doan,ma_phien_ban,ma_tai_lieu,tieu_de,noi_dung,loai_muc,chi_so_muc,dau_van_ban,cuoi_van_ban,so_token,da_duyet,nguoi_duyet,ngay_duyet,vi_tri_nguon) VALUES (%s,%s,%s,%s,%s,%s,%s,0,%s,%s,TRUE,%s,%s,%s)',
                        (version+'-'+str(index),version,doc_id,(catalog[disease]['ten_hien_thi']+' · ' if disease else '')+source['tieu_de'],c['text'],section,n,len(c['text']),c['tokens'],user,date.today(),Jsonb(provenance)))
            db.execute("UPDATE tac_vu_nhap_tai_lieu SET trang_thai='da_duyet',ma_phien_ban=%s WHERE ma_tac_vu=%s",(version,identifier))
            self.audit(db,user,'duyet_tai_lieu',identifier,{'version':version,'selected':choices,'report_hash':report_hash,'note':note,'official':official,'source_checked':checked,'purpose':purpose,'review_scope':'document' if purpose=='rag' else 'curated_library','page_decisions':[{k:v for k,v in r.items() if k!='payload'} for r in page_decisions]})
            return version
