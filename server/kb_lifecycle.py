"""Source-bound retrieval QA and transactional publication. No patient data access."""
import hashlib
import json
import math
import tempfile
import asyncio
from pathlib import Path
from uuid import uuid4
import httpx
import psycopg
from psycopg.types.json import Jsonb
from kb_pipeline import digest, MODEL, REVISION
from kb_release import build_candidate
from kb_qa import run as run_qa


def canonical(db, version, allow_revoked=False):
    body, manifest = build_candidate(db, version,allow_revoked=allow_revoked)
    return body, manifest


async def verify_embedding(retriever):
    async with httpx.AsyncClient(timeout=15) as client:
        response=await client.get(retriever.embedding_url.removesuffix('/v1')+'/health'); response.raise_for_status()
        identity=response.json()
        if (identity.get('model'),identity.get('revision'),identity.get('dimension')) != (MODEL,REVISION,1024):
            raise ValueError('Dịch vụ embedding sai hợp đồng.')


async def evaluate(store, version, suite, user, evaluator=run_qa, mode='dense', index_session_factory=None):
    from reranking import retrieval_config, checked_config
    requested = retrieval_config(mode)
    def load_candidate():
        with store.connect() as db:
            return canonical(db,version,allow_revoked=True)
    body, manifest = await asyncio.to_thread(load_candidate)
    with tempfile.TemporaryDirectory(prefix='kb-evaluation-') as folder:
        path = Path(folder)
        (path/'kb.jsonl').write_bytes(body.encode())
        (path/'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
        if index_session_factory:
            report = await evaluator(path, suite, mode=mode, index_session_factory=index_session_factory)
        else:
            report = await evaluator(path, suite) if mode=='dense' else await evaluator(path,suite,mode=mode)
    actual = checked_config(report.get('retrieval_config'))
    if actual != requested:
        raise ValueError('Báo cáo không đúng cấu hình truy xuất đã chọn.')
    report['retrieval_config'] = actual
    if (report.get('version'), report.get('kb_sha256'), report.get('suite_sha256')) != (
            version, manifest['kb_sha256'], digest(suite)):
        raise ValueError('Báo cáo không khớp candidate hoặc bộ câu hỏi.')
    def persist_evaluation():
        with store.connect() as db:
            db.execute('SELECT ma_kho FROM kho_kien_thuc_dang_dung FOR UPDATE')
            active = db.execute('SELECT ma_phien_ban FROM kho_kien_thuc_dang_dung').fetchone()
            if active and active['ma_phien_ban'] == version:
                raise ValueError('Thu hồi phiên bản đang phục vụ trước khi kiểm định lại.')
            current, _ = canonical(db, version,allow_revoked=True)
            if current != body:
                raise ValueError('Nội dung đã thay đổi trong khi kiểm định.')
            db.execute('''INSERT INTO kiem_dinh_kien_thuc(ma_phien_ban,ma_bam_kb,bo_cau_hoi,bao_cao,noi_dung_kb,nguoi_kiem_tra)
              VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT(ma_phien_ban) DO UPDATE SET
              ma_bam_kb=EXCLUDED.ma_bam_kb,bo_cau_hoi=EXCLUDED.bo_cau_hoi,bao_cao=EXCLUDED.bao_cao,
              noi_dung_kb=EXCLUDED.noi_dung_kb,nguoi_kiem_tra=EXCLUDED.nguoi_kiem_tra,ngay_kiem_tra=now(),
              nguoi_xac_nhan=NULL,ghi_nhan_doi_chieu=NULL,ngay_xac_nhan=NULL,da_thu_hoi=FALSE,bao_cao_cau_tra_loi=NULL''',
              (version,manifest['kb_sha256'],Jsonb(suite),Jsonb(report),body,user))
            db.execute('UPDATE phien_ban_kho_kien_thuc SET da_kiem_tra=FALSE,nguong_truy_hoi=NULL,da_thu_hoi=FALSE WHERE ma_phien_ban=%s',(version,))
            store.audit(db,user,'kiem_dinh_truy_xuat',None,{'version':version,'passed':report['retrieval_passed'],'report_hash':digest(report)})
    await asyncio.to_thread(persist_evaluation)
    return report


def eligible(row):
    if not row: raise ValueError('Chạy kiểm định từ dashboard trước.')
    report = row['bao_cao']; threshold = report.get('retrieval_threshold')
    from reranking import checked_config
    checked_config(report.get('retrieval_config'))
    if report.get('retrieval_passed') is not True or isinstance(threshold,bool) or not isinstance(threshold,(int,float)) or not math.isfinite(threshold) or not 0 < threshold <= 1:
        raise ValueError('Kết quả truy xuất chưa đạt yêu cầu.')
    if (report.get('embedding_model'),report.get('embedding_revision')) != (MODEL,REVISION):
        raise ValueError('Báo cáo sai model/revision embedding.')
    if report.get('kb_sha256') != row['ma_bam_kb'] or report.get('suite_sha256') != digest(row['bo_cau_hoi']):
        raise ValueError('Hash kiểm định không khớp.')
    if hashlib.sha256(row['noi_dung_kb'].encode()).hexdigest() != row['ma_bam_kb']:
        raise ValueError('Snapshot KB đã bị thay đổi.')
    if row['da_thu_hoi']: raise ValueError('Phiên bản đã thu hồi; kiểm định lại trước khi công bố.')
    return threshold


async def preview_answers(store,version,user,report_hash,indexer=None,llm=None,device_session_factory=None):
    from app import Chunk, Knowledge, create_app, LMStudio
    import os
    from vector_store import QdrantKnowledge
    def load_preview_candidate():
        with store.connect() as db:
            active=db.execute('SELECT ma_phien_ban FROM kho_kien_thuc_dang_dung').fetchone()
            if active and active['ma_phien_ban']==version: raise ValueError('Thu hồi trước khi tạo lại câu trả lời kiểm định.')
            row=db.execute('SELECT * FROM kiem_dinh_kien_thuc WHERE ma_phien_ban=%s',(version,)).fetchone()
            threshold=eligible(row)
            if digest(row['bao_cao']) != report_hash: raise ValueError('Báo cáo đã thay đổi.')
            body,_=canonical(db,version)
            if body != row['noi_dung_kb']: raise ValueError('KB đã thay đổi sau kiểm định.')
            return row,threshold,body
    row,threshold,body=await asyncio.to_thread(load_preview_candidate)
    kb=Knowledge([Chunk.model_validate_json(line) for line in body.splitlines()],version,True,threshold,MODEL,1024,row['bao_cao'].get('retrieval_config'))
    retriever=QdrantKnowledge(kb); retriever.collection='qa_cau_tra_loi_'+uuid4().hex
    samples=[]
    try:
        async def index_candidate():
            if indexer: await indexer(retriever)
            else:
                await verify_embedding(retriever)
                await retriever.index()
        if not indexer and device_session_factory:
            async with device_session_factory(): await index_candidate()
        else: await index_candidate()
        # Run the same API/quote validation as Android against an isolated candidate.
        preview_model=llm or LMStudio(os.environ.get('LM_STUDIO_URL','http://127.0.0.1:1234/v1'),os.environ.get('LM_STUDIO_MODEL','gemma-4-e2b-it'))
        preview_app=create_app(knowledge=kb,llm=preview_model,retriever=retriever)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=preview_app),base_url='http://candidate.local') as client:
            for case in row['bo_cau_hoi']['evaluation']:
                response=await client.post('/api/chat',json={'question':case['question']})
                response.raise_for_status()
                samples.append({'question':case['question'],'expected_ids':case['expected_ids'],'response':response.json()})
        preview={'report_hash':report_hash,'kb_sha256':row['ma_bam_kb'],'model':preview_model.model,'samples':samples}
        def persist_preview():
            with store.connect() as db:
                db.execute('SELECT ma_kho FROM kho_kien_thuc_dang_dung FOR UPDATE')
                active=db.execute('SELECT ma_phien_ban FROM kho_kien_thuc_dang_dung').fetchone()
                if active and active['ma_phien_ban']==version: raise ValueError('Phiên bản vừa được công bố; không thay đổi đối chiếu đang dùng.')
                fresh=db.execute('SELECT * FROM kiem_dinh_kien_thuc WHERE ma_phien_ban=%s FOR UPDATE',(version,)).fetchone()
                eligible(fresh)
                if digest(fresh['bao_cao']) != report_hash or fresh['noi_dung_kb'] != body:
                    raise ValueError('Kiểm định đã thay đổi trong khi tạo câu trả lời.')
                db.execute('UPDATE kiem_dinh_kien_thuc SET bao_cao_cau_tra_loi=%s,nguoi_xac_nhan=NULL,ngay_xac_nhan=NULL,ghi_nhan_doi_chieu=NULL WHERE ma_phien_ban=%s',(Jsonb(preview),version))
                store.audit(db,user,'tao_cau_tra_loi_kiem_dinh',None,{'version':version,'samples':len(samples),'preview_hash':digest(preview)})
        await asyncio.to_thread(persist_preview)
        return preview
    finally:
        if not indexer:
            async with httpx.AsyncClient(timeout=15,headers=retriever.headers) as client:
                response=await client.delete(f'{retriever.url}/collections/{retriever.collection}')
                if response.status_code not in (200,404): response.raise_for_status()


def checked_preview(row):
    preview=row.get('bao_cao_cau_tra_loi')
    if not preview or preview.get('report_hash') != digest(row['bao_cao']) or preview.get('kb_sha256') != row['ma_bam_kb']:
        raise ValueError('Tạo và đối chiếu câu trả lời trên tập evaluation trước khi xác nhận.')
    if len(preview.get('samples',[])) != len(row['bo_cau_hoi']['evaluation']):
        raise ValueError('Thiếu câu trả lời kiểm định.')
    for sample,case in zip(preview['samples'],row['bo_cau_hoi']['evaluation'],strict=True):
        if sample['question'] != case['question'] or sample['expected_ids'] != case['expected_ids']:
            raise ValueError('Câu trả lời không khớp bộ câu hỏi đã kiểm định.')
        response=sample['response']; cited={c['id'] for c in response.get('citations',[])}
        if not case['expected_ids']:
            if response.get('status') not in ('refused','blocked') or cited:
                raise ValueError('Có câu không đủ nguồn nhưng trợ lý vẫn trả lời; cần sửa rồi kiểm định lại.')
        elif response.get('status') not in ('answered','fallback') or not cited or not cited.issubset(case['expected_ids']):
            raise ValueError('Có câu có nguồn chưa trả lời đúng đoạn đã đối chiếu; cần sửa rồi kiểm định lại.')


def confirm(store, version, user, report_hash, note, source_checked, answers_checked):
    if not source_checked or not answers_checked or len(note.strip()) < 30:
        raise ValueError('Cần đối chiếu nguồn, câu trả lời/trích dẫn và ghi nhận kiểm tra ít nhất 30 ký tự.')
    with store.connect() as db:
        row = db.execute('SELECT * FROM kiem_dinh_kien_thuc WHERE ma_phien_ban=%s FOR UPDATE',(version,)).fetchone()
        eligible(row)
        checked_preview(row)
        if digest(row['bao_cao']) != report_hash: raise ValueError('Báo cáo đã thay đổi; tải lại trang.')
        body, _ = canonical(db, version)
        if body != row['noi_dung_kb']: raise ValueError('KB đã thay đổi sau kiểm định.')
        db.execute('UPDATE kiem_dinh_kien_thuc SET nguoi_xac_nhan=%s,ghi_nhan_doi_chieu=%s,ngay_xac_nhan=now() WHERE ma_phien_ban=%s',(user,note,version))
        store.audit(db,user,'xac_nhan_kiem_dinh',None,{'version':version,'report_hash':report_hash,'note':note})


def confirm_source_rights(store, version, user, *, allow_storage, allow_chunking, allow_vectorization, allow_quoting, basis):
    scopes=(allow_storage,allow_chunking,allow_vectorization,allow_quoting)
    if any(value is not True for value in scopes) or len(basis.strip()) < 30:
        raise ValueError('Chỉ xác nhận khi căn cứ cho phép đủ cả lưu PDF, trích xuất/chia chunk, vector hóa và trích dẫn; ghi căn cứ ít nhất 30 ký tự.')
    with store.connect() as db:
        db.execute('SELECT ma_kho FROM kho_kien_thuc_dang_dung FOR UPDATE')
        active=db.execute('SELECT ma_phien_ban FROM kho_kien_thuc_dang_dung').fetchone()
        if active and active['ma_phien_ban']==version:
            raise ValueError('Thu hồi phiên bản đang phục vụ trước khi cập nhật xác nhận quyền.')
        if db.execute('SELECT 1 FROM ban_phat_hanh_kien_thuc WHERE ma_phien_ban=%s',(version,)).fetchone():
            raise ValueError('Xác nhận quyền theo từng tài liệu PDF thành viên, không xác nhận ở bản ghép.')
        body,manifest=canonical(db,version)
        db.execute('''INSERT INTO xac_nhan_quyen_tai_lieu(ma_phien_ban,ma_bam_kb,ma_bam_nguon,
          cho_phep_luu_pdf,cho_phep_trich_xuat_va_chia_chunk,cho_phep_vector_hoa,
          cho_phep_trich_dan_trong_ung_dung,can_cu,nguoi_xac_nhan)
          VALUES (%s,%s,%s,TRUE,TRUE,TRUE,TRUE,%s,%s)
          ON CONFLICT(ma_phien_ban) DO UPDATE SET ma_bam_kb=EXCLUDED.ma_bam_kb,
          ma_bam_nguon=EXCLUDED.ma_bam_nguon,cho_phep_luu_pdf=TRUE,
          cho_phep_trich_xuat_va_chia_chunk=TRUE,cho_phep_vector_hoa=TRUE,
          cho_phep_trich_dan_trong_ung_dung=TRUE,can_cu=EXCLUDED.can_cu,
          nguoi_xac_nhan=EXCLUDED.nguoi_xac_nhan,ngay_xac_nhan=now()''',
          (version,manifest['kb_sha256'],manifest['source_sha256'],basis.strip(),user))
        store.audit(db,user,'xac_nhan_quyen_tai_lieu',None,{'version':version,'kb_hash':manifest['kb_sha256'],
            'source_hash':manifest['source_sha256'],'scopes':['storage','chunking','vectorization','in_app_quotation']})


def require_source_rights(db, version, manifest):
    members=manifest.get('members') or [{'version':version,'kb_sha256':manifest['kb_sha256']}]
    for member in members:
        source_version=member['version']
        row=db.execute('''SELECT r.ma_bam_kb,r.ma_bam_nguon,v.ma_bam_nguon AS current_source_hash,
          r.cho_phep_luu_pdf,r.cho_phep_trich_xuat_va_chia_chunk,r.cho_phep_vector_hoa,r.cho_phep_trich_dan_trong_ung_dung
          FROM phien_ban_kho_kien_thuc v LEFT JOIN xac_nhan_quyen_tai_lieu r USING(ma_phien_ban)
          WHERE v.ma_phien_ban=%s''',(source_version,)).fetchone()
        if (not row or not row['ma_bam_kb'] or row['ma_bam_kb']!=member['kb_sha256']
            or row['ma_bam_nguon']!=row['current_source_hash']
            or not all(row[key] is True for key in ('cho_phep_luu_pdf','cho_phep_trich_xuat_va_chia_chunk','cho_phep_vector_hoa','cho_phep_trich_dan_trong_ung_dung'))):
            raise ValueError('Chưa có xác nhận quyền hợp lệ cho tài liệu nguồn '+source_version+'.')


async def publish(store, version, user, report_hash, indexer=None,device_session_factory=None):
    from app import Chunk, Knowledge
    from vector_store import QdrantKnowledge
    def load_publication_candidate():
        with store.connect() as db:
            active=db.execute('SELECT ma_phien_ban FROM kho_kien_thuc_dang_dung').fetchone()
            if active and active['ma_phien_ban']==version: raise ValueError('Phiên bản này đã đang phục vụ app.')
            row = db.execute('SELECT * FROM kiem_dinh_kien_thuc WHERE ma_phien_ban=%s',(version,)).fetchone()
            threshold = eligible(row)
            checked_preview(row)
            if not row['nguoi_xac_nhan'] or digest(row['bao_cao']) != report_hash:
                raise ValueError('Chưa xác nhận kiểm định hoặc báo cáo đã thay đổi.')
            body, manifest = canonical(db,version)
            if body != row['noi_dung_kb']: raise ValueError('KB đã thay đổi sau kiểm định.')
            require_source_rights(db,version,manifest)
            return row,threshold,body
    row,threshold,body=await asyncio.to_thread(load_publication_candidate)
    kb = Knowledge([Chunk.model_validate_json(line) for line in body.splitlines()],version,True,threshold,MODEL,1024,row['bao_cao'].get('retrieval_config'))
    retriever = QdrantKnowledge(kb); retriever.collection = 'kb_cong_bo_' + uuid4().hex
    activated = False
    try:
        async def index_candidate():
            if indexer: await indexer(retriever)
            else:
                await verify_embedding(retriever)
                await retriever.index()
        if not indexer and device_session_factory:
            async with device_session_factory(): await index_candidate()
        else: await index_candidate()
        def activate_publication():
            with store.connect() as db:
                # Serialize activation/revocation; repeat every integrity gate after indexing.
                db.execute('SELECT ma_kho FROM kho_kien_thuc_dang_dung FOR UPDATE')
                active=db.execute('SELECT ma_phien_ban FROM kho_kien_thuc_dang_dung').fetchone()
                if active and active['ma_phien_ban']==version: raise ValueError('Phiên bản vừa được công bố từ thao tác khác.')
                fresh=db.execute('SELECT * FROM kiem_dinh_kien_thuc WHERE ma_phien_ban=%s FOR UPDATE',(version,)).fetchone()
                eligible(fresh)
                checked_preview(fresh)
                if fresh['ngay_xac_nhan'] != row['ngay_xac_nhan'] or digest(fresh['bao_cao']) != report_hash:
                    raise ValueError('Kiểm định đã thay đổi trong khi lập chỉ mục.')
                current,current_manifest=canonical(db,version)
                if current != body: raise ValueError('KB đã thay đổi trong khi lập chỉ mục.')
                require_source_rights(db,version,current_manifest)
                db.execute('UPDATE phien_ban_kho_kien_thuc SET da_kiem_tra=TRUE,nguong_truy_hoi=%s WHERE ma_phien_ban=%s',(threshold,version))
                db.execute("UPDATE kho_kien_thuc_dang_dung SET ma_phien_ban=%s,ten_collection=%s,lan_cap_nhat=lan_cap_nhat+1,ngay_cap_nhat=now() WHERE ma_kho='chinh'",(version,retriever.collection))
                store.audit(db,user,'cong_bo_kien_thuc',None,{'version':version,'collection':retriever.collection,'report_hash':report_hash})
        await asyncio.to_thread(activate_publication)
        activated=True
        return {'version':version,'published':True}
    finally:
        if not activated and not indexer:
            # If commit acknowledgement was lost, never delete a possibly active collection.
            safe_to_delete=False
            def can_delete_candidate():
                with store.connect() as db:
                    active=db.execute('SELECT ten_collection FROM kho_kien_thuc_dang_dung').fetchone()
                    return not active or active['ten_collection']!=retriever.collection
            try: safe_to_delete=await asyncio.to_thread(can_delete_candidate)
            except psycopg.Error: pass
            if safe_to_delete:
                async with httpx.AsyncClient(timeout=15,headers=retriever.headers) as client:
                    response=await client.delete(f'{retriever.url}/collections/{retriever.collection}')
                    if response.status_code not in (200,404): response.raise_for_status()


def revoke(store, version, user, reason):
    if len(reason.strip()) < 5: raise ValueError('Ghi lý do thu hồi.')
    with store.connect() as db:
        db.execute('SELECT ma_kho FROM kho_kien_thuc_dang_dung FOR UPDATE')
        row=db.execute('SELECT ma_phien_ban FROM phien_ban_kho_kien_thuc WHERE ma_phien_ban=%s FOR UPDATE',(version,)).fetchone()
        if not row: raise ValueError('Không tìm thấy phiên bản.')
        dependents=db.execute('SELECT ma_ban_phat_hanh FROM tai_lieu_trong_ban_phat_hanh WHERE ma_phien_ban_tai_lieu=%s',(version,)).fetchall()
        affected=sorted({version,*[d['ma_ban_phat_hanh'] for d in dependents]})
        db.execute('UPDATE kiem_dinh_kien_thuc SET da_thu_hoi=TRUE WHERE ma_phien_ban=ANY(%s)',(affected,))
        db.execute("UPDATE kho_kien_thuc_dang_dung SET ma_phien_ban=NULL,ten_collection=NULL,lan_cap_nhat=lan_cap_nhat+1,ngay_cap_nhat=now() WHERE ma_phien_ban=ANY(%s)",(affected,))
        db.execute('UPDATE phien_ban_kho_kien_thuc SET da_kiem_tra=FALSE,nguong_truy_hoi=NULL,da_thu_hoi=TRUE WHERE ma_phien_ban=ANY(%s)',(affected,))
        store.audit(db,user,'thu_hoi_kien_thuc',None,{'version':version,'reason':reason,'affected_versions':affected})
    return affected


class ActiveKnowledge:
    """Check PostgreSQL on every request; DB unavailable means no medical evidence."""
    def __init__(self, store): self.store=store
    def __call__(self):
        from app import Chunk, Knowledge
        from vector_store import QdrantKnowledge
        empty=(Knowledge([],'unpublished',False,None,MODEL,1024),None)
        try:
            with self.store.connect() as db:
                row=db.execute('''SELECT p.*,k.*,v.da_kiem_tra FROM kho_kien_thuc_dang_dung p
                    JOIN kiem_dinh_kien_thuc k USING(ma_phien_ban)
                    JOIN phien_ban_kho_kien_thuc v USING(ma_phien_ban) WHERE ma_kho='chinh' AND NOT v.da_thu_hoi
                    AND NOT EXISTS(SELECT 1 FROM tai_lieu_trong_ban_phat_hanh m
                    JOIN phien_ban_kho_kien_thuc s ON s.ma_phien_ban=m.ma_phien_ban_tai_lieu
                    WHERE m.ma_ban_phat_hanh=v.ma_phien_ban AND s.da_thu_hoi)''').fetchone()
            if not row or not row['da_kiem_tra'] or not row['nguoi_xac_nhan']: return empty
            threshold=eligible(row)
            checked_preview(row)
            chunks=[Chunk.model_validate_json(line) for line in row['noi_dung_kb'].splitlines()]
            if not chunks or any(not c.verified for c in chunks): return empty
            kb=Knowledge(chunks,row['ma_phien_ban'],True,threshold,MODEL,1024,row['bao_cao'].get('retrieval_config'))
            retriever=QdrantKnowledge(kb); retriever.collection=row['ten_collection']
            retriever.activation=row['lan_cap_nhat']
            return kb,retriever
        except (psycopg.Error,ValueError,KeyError,TypeError): return empty
