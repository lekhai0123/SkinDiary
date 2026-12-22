"""Local-only authenticated document workbench. No access to patient journal."""
import hashlib
import hmac
import json
import os
from pathlib import Path
import time
import io
import zipfile
import threading
import asyncio
from contextlib import asynccontextmanager
from uuid import UUID, uuid4
from fastapi import FastAPI, HTTPException, Request, Response, UploadFile, Form, Depends, BackgroundTasks
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from dotenv import load_dotenv
from psycopg.types.json import Jsonb
from admin_store import AdminStore, ROOT
from ocr.parse_pdf import validate_source
from request_limits import RequestBodyLimitMiddleware
from model_device_session import ModelDeviceSessionError, gpu_embedding_session_with_lm_studio

load_dotenv(ROOT/'.env')
RUNTIME = ROOT/'infra/runtime/admin-documents'
ASSETS = ROOT/'admin/web'
# Reserve room to offload the reranker (2 GiB) and retain the embedding
# transition's own CPU-headroom requirement (3 GiB).
GPU_INDEX_MIN_CPU_FREE_BYTES = (2048 + 3072) * 1024**2

def gpu_indexing_blockers(*, control_ready: bool, ram_free_bytes: int | None) -> list[str]:
    blockers=[]
    if not control_ready: blockers.append('model_control_unavailable')
    if not isinstance(ram_free_bytes,int) or ram_free_bytes < GPU_INDEX_MIN_CPU_FREE_BYTES:
        blockers.append('insufficient_system_memory')
    return blockers

class Login(BaseModel):
    model_config = ConfigDict(extra='forbid')
    username: str = Field(min_length=1,max_length=80)
    password: str = Field(min_length=1,max_length=200)
class Choice(BaseModel):
    model_config = ConfigDict(extra='forbid')
    index: int = Field(ge=0)
    class_id: str | None = Field(default=None,min_length=1,max_length=100)
    section: str = Field(min_length=1,max_length=30)
class Review(BaseModel):
    model_config = ConfigDict(extra='forbid')
    report_hash: str = Field(min_length=64,max_length=64)
    choices: list[Choice] = Field(min_length=1,max_length=20000)
    purpose: str = Field(default='library',pattern='^(rag|library)$')
    correction_hash: str | None = Field(default=None,min_length=64,max_length=64)
    preparation_hash: str | None = Field(default=None,min_length=64,max_length=64)
    selection_hash: str | None = Field(default=None,min_length=64,max_length=64)
    official: bool
    checked: bool
    note: str = Field(min_length=10,max_length=2000)
class Retry(BaseModel):
    mode: str = 'auto'
class Correction(BaseModel):
    model_config=ConfigDict(extra='forbid')
    report_hash: str = Field(min_length=64,max_length=64)
    text: str | None = Field(default=None,min_length=1,max_length=4000)
    reason: str = Field(default='',max_length=1000)
    correction_hash: str | None = Field(default=None,min_length=64,max_length=64)
class PageDecision(BaseModel):
    model_config=ConfigDict(extra='forbid')
    report_hash: str = Field(min_length=64,max_length=64)
    preparation_hash: str = Field(min_length=64,max_length=64)
    pages: list[int] = Field(min_length=1,max_length=500)
    action: str = Field(pattern='^(loai|hoan_tac)$')
    reason: str = Field(min_length=5,max_length=2000)
class PageRecovery(BaseModel):
    model_config=ConfigDict(extra='forbid')
    report_hash: str = Field(min_length=64,max_length=64)
    preparation_hash: str = Field(min_length=64,max_length=64)
    kind: str = Field(pattern='^(nhap_tay|trich_lai)$')
    mode: str = Field(default='auto',pattern='^(auto|off|force)$')
    text: str | None = Field(default=None,max_length=60000)
    reason: str = Field(min_length=5,max_length=2000)
class PageAcceptance(BaseModel):
    model_config=ConfigDict(extra='forbid')
    report_hash: str = Field(min_length=64,max_length=64)
    preparation_hash: str = Field(min_length=64,max_length=64)
    result_hash: str = Field(min_length=64,max_length=64)
    checked: bool = Field(strict=True)
class Selection(BaseModel):
    model_config=ConfigDict(extra='forbid')
    report_hash: str = Field(min_length=64,max_length=64)
    preparation_hash: str = Field(min_length=64,max_length=64)
    selection_hash: str = Field(min_length=64,max_length=64)
    policy: dict

async def correction_tokens(text,title):
    import httpx
    from kb_pipeline import MODEL,REVISION
    url=os.environ.get('EMBEDDING_URL','http://127.0.0.1:8766/v1').rstrip('/').removesuffix('/v1')
    try:
        counts=[]
        async with httpx.AsyncClient(timeout=15) as client:
            for value in (text,title+'\n'+text):
                r=await client.post(url+'/tokenize',json={'model':MODEL,'input':value});r.raise_for_status();body=r.json()
                if (body.get('model'),body.get('revision'),body.get('max_tokens'))!=(MODEL,REVISION,1024) or type(body.get('tokens')) is not int:
                    raise ValueError('Dịch vụ tokenizer không đúng model/phiên bản.')
                counts.append(body['tokens'])
        if not 1<=counts[1]<=1024:raise ValueError('Bản sửa vượt ngân sách embedding; rút ngắn hoặc chia lại đoạn.')
        return counts[0]
    except httpx.HTTPError:
        raise ValueError('Chưa kiểm tra được token. Kiểm tra dịch vụ embedding rồi lưu lại.')
class Reason(BaseModel):
    reason: str = Field(min_length=5,max_length=2000)
class Evaluation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    suite: dict
    use_reranker: bool = Field(default=False,strict=True)
    use_gpu_embedding: bool = Field(default=False,strict=True)
    draft_hash: str | None = Field(default=None,min_length=64,max_length=64)
    source_checked: bool = Field(default=False,strict=True)
class QuestionDraft(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_hash: str | None = Field(default=None,min_length=64,max_length=64)
    content: dict
class QuestionGeneration(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_hash: str | None = Field(default=None,min_length=64,max_length=64)
class Confirmation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    report_hash: str = Field(min_length=64,max_length=64)
    note: str = Field(min_length=30,max_length=4000)
    source_checked: bool
    answers_checked: bool
class SourceRightsConfirmation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    allow_storage: bool = Field(strict=True)
    allow_chunking: bool = Field(strict=True)
    allow_vectorization: bool = Field(strict=True)
    allow_quoting: bool = Field(strict=True)
    basis: str = Field(min_length=30,max_length=4000)
class Publication(BaseModel):
    model_config = ConfigDict(extra='forbid')
    report_hash: str = Field(min_length=64,max_length=64)
    use_gpu_embedding: bool = Field(default=False,strict=True)
class Bundle(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=3,max_length=200)
    versions: list[str] = Field(min_length=1,max_length=100)

def create_admin(store=None, runtime=None, origin='http://127.0.0.1:8767',qa_evaluator=None,kb_indexer=None,preview_llm=None,resource_monitor=None,question_generator=None,model_device_session_factory=None):
    store = store or AdminStore(os.environ['DATABASE_URL'])
    runtime = Path(runtime or RUNTIME); runtime.mkdir(parents=True,exist_ok=True)
    @asynccontextmanager
    async def lifespan(_api):
        with store.connect() as db:
            db.execute("UPDATE bo_cau_hoi_nhap SET trang_thai='loi',thong_bao_loi='Tạo câu hỏi bị gián đoạn khi server khởi động lại. Bản cũ được giữ; bấm thử lại.' WHERE trang_thai='dang_tao'")
        yield
    api = FastAPI(title='Nhật ký làn da — quản trị tài liệu',docs_url=None,redoc_url=None,lifespan=lifespan)
    # Reject oversized multipart bodies before Starlette spools the PDF to disk.
    api.add_middleware(RequestBodyLimitMiddleware, max_body_bytes=32*1024*1024)
    api.mount('/assets',StaticFiles(directory=ASSETS),name='assets')
    @api.get('/health')
    def health():
        try:
            with store.connect() as db: db.execute('SELECT 1')
            return {'status':'ok','service':'document-admin'}
        except Exception:
            return JSONResponse({'status':'not_ready','service':'document-admin'},status_code=503)
    attempts = {}
    render_lock = threading.Lock()
    work_lock = asyncio.Lock()
    from resource_monitor import ResourceMonitor
    resources = resource_monitor or ResourceMonitor()
    def gpu_session_factory():
        if model_device_session_factory:return model_device_session_factory
        return gpu_embedding_session_with_lm_studio
    @api.middleware('http')
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
            'Referrer-Policy':'no-referrer', 'X-Frame-Options':'SAMEORIGIN',
            'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'self'"})
        return response
    def check_origin(request):
        # ADMIN_PUBLIC_ORIGIN (.env) allows one extra tunnel hostname, e.g. https://admin.example.com
        if request.headers.get('origin') not in {origin, os.environ.get('ADMIN_PUBLIC_ORIGIN') or origin}:
            raise HTTPException(403,'Yêu cầu phải xuất phát từ cổng quản trị cục bộ.')
    def user(request: Request):
        session = store.session(request.cookies.get('admin_session'))
        if not session: raise HTTPException(401,'Đăng nhập để tiếp tục.')
        if request.method not in ('GET','HEAD'):
            check_origin(request)
            if not hmac.compare_digest(request.headers.get('x-csrf-token',''),session['ma_chong_gia_mao']):
                raise HTTPException(403,'Phiên thao tác không hợp lệ; tải lại trang.')
        return session
    @api.get('/')
    def page(): return FileResponse(ASSETS/'index.html')
    @api.post('/api/admin/login')
    def login(data:Login,request:Request,response:Response):
        check_origin(request)
        address = request.client.host if request.client else 'local'
        now = time.monotonic()
        attempts[address] = [t for t in attempts.get(address,[]) if now-t<60]
        if len(attempts[address])>=10: raise HTTPException(429,'Thử lại sau một phút.')
        attempts[address].append(now)
        result = store.login(data.username,data.password)
        if not result: raise HTTPException(401,'Tên đăng nhập hoặc mật khẩu chưa đúng.')
        token, csrf = result
        response.set_cookie('admin_session',token,httponly=True,samesite='strict',max_age=8*3600)
        attempts[address] = []
        return {'username':data.username,'csrf':csrf}
    @api.get('/api/admin/me')
    def me(session=Depends(user)): return {'username':session['ten_dang_nhap'],'csrf':session['ma_chong_gia_mao']}
    @api.get('/api/admin/resources')
    def machine_resources(session=Depends(user)):
        return resources.sample()
    @api.post('/api/admin/logout')
    def logout(response:Response,session=Depends(user)):
        with store.connect() as db: db.execute('DELETE FROM phien_quan_tri WHERE bam_phien=%s',(session['bam_phien'],))
        response.delete_cookie('admin_session'); return {'ok':True}
    @api.get('/api/admin/catalog')
    def catalog(session=Depends(user)):
        with store.connect() as db:
            return {'items':db.execute('SELECT ma_benh,ten_hien_thi FROM benh ORDER BY chi_so_lop_nghien_cuu').fetchall()}
    def attach_progress(job):
        job['progress'] = None
        if job['trang_thai'] == 'dang_xu_ly':
            try:
                progress = json.loads((runtime/str(job['ma_tac_vu'])/'parsed/progress.json').read_text(encoding='utf-8'))
                from ocr.progress import public_progress
                job['progress'] = public_progress(progress, job['ma_bam_pdf'])
            except (OSError,ValueError,KeyError,TypeError):
                pass
        return job
    @api.get('/api/admin/jobs')
    def jobs(session=Depends(user)):
        with store.connect() as db:
            rows=db.execute('SELECT ma_tac_vu,ten_tap_tin,thong_tin_nguon,trang_thai,ngay_tao,ma_phien_ban,ma_bam_pdf FROM tac_vu_nhap_tai_lieu ORDER BY ngay_tao DESC LIMIT 100').fetchall()
        import demo_kb
        return {'items':[attach_progress(row)|{'demo_published':demo_kb.is_published(row['ma_tac_vu'])} for row in rows]}
    @api.get('/api/admin/versions')
    def versions(session=Depends(user)):
        from kb_pipeline import digest
        with store.connect() as db:
            rows=db.execute('''SELECT v.ma_phien_ban,v.ngay_tao,k.bao_cao,k.nguoi_xac_nhan,k.ghi_nhan_doi_chieu,
                v.da_thu_hoi,k.bao_cao_cau_tra_loi,p.ten_collection,p.lan_cap_nhat,
                b.ten_ban_phat_hanh,t.thong_tin_nguon->>'tieu_de' AS ten_tai_lieu,
                q.ma_bam_kb AS rights_kb_hash,q.ma_bam_nguon AS rights_source_hash,
                q.nguoi_xac_nhan AS rights_reviewer,q.ngay_xac_nhan AS rights_reviewed_on,q.can_cu AS rights_basis,
                v.ma_bam_nguon AS current_source_hash FROM phien_ban_kho_kien_thuc v
                LEFT JOIN tac_vu_nhap_tai_lieu t USING(ma_phien_ban)
                LEFT JOIN ban_phat_hanh_kien_thuc b USING(ma_phien_ban)
                LEFT JOIN kiem_dinh_kien_thuc k USING(ma_phien_ban)
                LEFT JOIN xac_nhan_quyen_tai_lieu q USING(ma_phien_ban)
                LEFT JOIN kho_kien_thuc_dang_dung p USING(ma_phien_ban)
                WHERE t.ma_phien_ban IS NOT NULL OR b.ma_phien_ban IS NOT NULL ORDER BY v.ngay_tao DESC LIMIT 100''').fetchall()
            members=db.execute('SELECT * FROM tai_lieu_trong_ban_phat_hanh WHERE ma_ban_phat_hanh=ANY(%s) ORDER BY ma_phien_ban_tai_lieu',([r['ma_phien_ban'] for r in rows],)).fetchall() if rows else []
        for row in rows:
            row['report_hash']=digest(row['bao_cao']) if row['bao_cao'] else None
            row['members']=[m for m in members if m['ma_ban_phat_hanh']==row['ma_phien_ban']]
            if row['members']:
                with store.connect() as rights_db:
                    rights_rows=rights_db.execute('''SELECT r.ma_phien_ban,r.ma_bam_kb,r.ma_bam_nguon,v.ma_bam_nguon AS current_source_hash
                        FROM xac_nhan_quyen_tai_lieu r JOIN phien_ban_kho_kien_thuc v USING(ma_phien_ban)
                        WHERE r.ma_phien_ban=ANY(%s)''',([m['ma_phien_ban_tai_lieu'] for m in row['members']],)).fetchall()
                rights_by_version={r['ma_phien_ban']:r for r in rights_rows}
                row['rights_ready']=all((r:=rights_by_version.get(m['ma_phien_ban_tai_lieu'])) is not None
                    and r['ma_bam_kb']==m['ma_bam_kb'] and r['ma_bam_nguon']==r['current_source_hash'] for m in row['members'])
            else:
                row['rights_ready']=bool(row['rights_kb_hash'] and row['rights_source_hash']==row['current_source_hash'])
        return {'items':rows}
    @api.post('/api/admin/bundles',status_code=201)
    def new_bundle(data:Bundle,session=Depends(user)):
        from kb_bundle import create_bundle
        try: version=create_bundle(store,data.title,data.versions,session['ten_dang_nhap'])
        except ValueError as exc: raise HTTPException(409,str(exc))
        return {'version':version,'published':False,'qa_validated':False}
    @api.get('/api/admin/versions/{version}/candidate')
    def version_candidate(version:str,session=Depends(user)):
        from kb_release import build_candidate
        try:
            with store.connect() as db: body,manifest=build_candidate(db,version)
        except ValueError as exc: raise HTTPException(409,str(exc))
        buffer=io.BytesIO()
        with zipfile.ZipFile(buffer,'w',zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('kb.jsonl',body.encode())
            archive.writestr('manifest.json',json.dumps(manifest,ensure_ascii=False,indent=2).encode())
        return Response(buffer.getvalue(),media_type='application/zip',headers={'Content-Disposition':'attachment; filename="candidate.zip"'})
    @api.get('/api/admin/versions/{version}/resource-plan')
    async def version_resource_plan(version:str,session=Depends(user)):
        from kb_release import build_candidate
        from model_device_session import EMBEDDING_MODEL,EMBEDDING_REVISION,RERANKER_MODEL,RERANKER_REVISION
        import httpx
        try:
            def read_candidate():
                with store.connect() as db:return build_candidate(db,version)[1]
            manifest=await asyncio.to_thread(read_candidate)
        except ValueError as exc:raise HTTPException(409,str(exc))
        chunk_count=manifest['chunk_count']
        metrics=await asyncio.to_thread(resources.sample)
        gpu=metrics.get('gpu',{})
        device_state={'embedding':None,'reranker':None}
        embedding_url=os.environ.get('EMBEDDING_URL','http://127.0.0.1:8766/v1').rstrip('/').removesuffix('/v1')
        reranker_url=os.environ.get('RERANKER_URL','http://127.0.0.1:8768').rstrip('/')
        try:
            async with httpx.AsyncClient(timeout=4) as client:
                for name,url in (('embedding',embedding_url),('reranker',reranker_url)):
                    response=await client.get(url+'/health');response.raise_for_status();health=response.json()
                    if not isinstance(health,dict):raise ValueError('invalid model health')
                    expected=(EMBEDDING_MODEL,EMBEDDING_REVISION,1024) if name=='embedding' else (RERANKER_MODEL,RERANKER_REVISION)
                    actual=(health.get('model'),health.get('revision'),health.get('dimension')) if name=='embedding' else (health.get('model'),health.get('revision'))
                    device_state[name]={'device':health.get('device'),'device_control_enabled':health.get('device_control_enabled') is True,
                        'identity_valid':actual==expected and health.get('device') in ('cpu','cuda')}
        except (httpx.HTTPError,ValueError):
            device_state={'embedding':None,'reranker':None}
        devices=gpu.get('devices') or []
        memory=devices[0] if devices else {}
        total=memory.get('memory_total_bytes');used=memory.get('memory_used_bytes')
        free=max(0,total-used) if isinstance(total,int) and isinstance(used,int) else None
        control_ready=all(isinstance(device_state[name],dict) and device_state[name]['device_control_enabled'] and device_state[name]['identity_valid'] for name in device_state)
        ram=metrics.get('ram',{})
        ram_total=ram.get('total_bytes');ram_used=ram.get('used_bytes')
        ram_free=max(0,ram_total-ram_used) if isinstance(ram_total,int) and isinstance(ram_used,int) else None
        blockers=gpu_indexing_blockers(control_ready=control_ready,ram_free_bytes=ram_free)
        warning_threshold=500
        return {'version':version,'chunk_count':chunk_count,'gpu_warning_threshold':warning_threshold,
            'recommend_gpu_embedding':chunk_count>=warning_threshold,'gpu_indexing_available':not blockers,
            'gpu_indexing_blockers':blockers,
            'model_devices':device_state,'gpu':{'status':gpu.get('status'),'name':memory.get('name'),
                'free_bytes':free,'total_bytes':total},
            'system_ram':{'free_bytes':ram_free,'total_bytes':ram_total,
                'minimum_free_bytes_for_gpu_swap':GPU_INDEX_MIN_CPU_FREE_BYTES},
            'benchmark_reference':{'cpu_embedding_chunks':8,'cpu_embedding_seconds':12.93,
                'gpu_full_index_chunks':7080,'gpu_full_index_seconds':188.222,
                'note':'Tham khảo tuyến tính trên cùng máy; phép đo CPU chỉ gồm embedding mẫu, còn phép đo GPU gồm embedding và Qdrant. Không phải cam kết thời gian.'}}
    @api.post('/api/admin/versions/{version}/evaluate')
    async def evaluate_version(version:str,data:Evaluation,session=Depends(user)):
        from kb_lifecycle import evaluate
        from kb_qa import validate_suite
        from kb_release import build_candidate
        import httpx
        try:
            # Bound workload before entering the embedding/indexing pipeline.
            if len(json.dumps(data.suite))>256*1024 or sum(len(data.suite.get(s,[])) for s in ('calibration','evaluation'))>200:
                raise ValueError('Giới hạn 200 câu hỏi, 256 KB mỗi bộ kiểm định.')
            def candidate_body():
                with store.connect() as db:return build_candidate(db,version,allow_revoked=True)[0]
            body=await asyncio.to_thread(candidate_body)
            validate_suite(data.suite,{json.loads(line)['id'] for line in body.splitlines()})
            if data.suite.get('reviewed_by') != session['ten_dang_nhap']:
                raise ValueError('reviewed_by phải là tài khoản đang đối chiếu nhãn câu hỏi.')
            if data.draft_hash is not None:
                from qa_drafts import read
                draft=await asyncio.to_thread(read,store,version)
                if not data.source_checked:raise ValueError('Đối chiếu nguồn và các câu cần từ chối trước khi kiểm định.')
                if not draft or draft['status']!='san_sang' or draft['hash']!=data.draft_hash or draft['content']!={s:data.suite.get(s) for s in ('calibration','evaluation')}:
                    raise ValueError('Bộ câu hỏi chưa lưu hoặc đã thay đổi; lưu và đối chiếu lại.')
                def record_question_review():
                    with store.connect() as db:store.audit(db,session['ten_dang_nhap'],'xac_nhan_bo_cau_hoi',None,{'version':version,'hash':data.draft_hash,'source_checked':True})
                await asyncio.to_thread(record_question_review)
            kwargs={'evaluator':qa_evaluator} if qa_evaluator else {}
            if work_lock.locked(): raise HTTPException(409,'Một kiểm định/lập chỉ mục đang chạy; đợi hoàn tất rồi thử lại.')
            device_factory=gpu_session_factory() if data.use_gpu_embedding else None
            async with work_lock:
                return await evaluate(store,version,data.suite,session['ten_dang_nhap'],
                    mode='rerank' if data.use_reranker else 'dense',index_session_factory=device_factory,**kwargs)
        except (ValueError,TypeError,KeyError) as exc: raise HTTPException(409,str(exc))
        except ModelDeviceSessionError as exc:raise HTTPException(409,'Không thể dành GPU an toàn cho embedding ('+str(exc)+').') from None
        except httpx.HTTPError: raise HTTPException(503,'Dịch vụ embedding/Qdrant chưa sẵn sàng; chưa lưu kiểm định.')
    @api.get('/api/admin/versions/{version}/questions')
    def question_draft(version:str,session=Depends(user)):
        from qa_drafts import read
        try:return {'draft':read(store,version)}
        except ValueError as exc:raise HTTPException(409,str(exc))
    @api.put('/api/admin/versions/{version}/questions')
    def save_questions(version:str,data:QuestionDraft,session=Depends(user)):
        from qa_drafts import save
        try:return {'draft':save(store,version,session['ten_dang_nhap'],data.expected_hash,data.content)}
        except (ValueError,KeyError,TypeError) as exc:raise HTTPException(409,str(exc))
    @api.post('/api/admin/versions/{version}/questions/generate',status_code=202)
    async def generate_questions(version:str,data:QuestionGeneration,background:BackgroundTasks,session=Depends(user)):
        from qa_drafts import start,generate
        if work_lock.locked():raise HTTPException(409,'Một tác vụ kiểm định/tạo câu hỏi đang chạy; đợi hoàn tất.')
        try:sources,kb_hash=await asyncio.to_thread(start,store,version,session['ten_dang_nhap'],data.expected_hash)
        except ValueError as exc:raise HTTPException(409,str(exc))
        async def task():
            async with work_lock:
                kwargs={'generator':question_generator} if question_generator else {}
                await generate(store,version,session['ten_dang_nhap'],sources,kb_hash,**kwargs)
        background.add_task(task)
        return {'status':'dang_tao'}
    @api.get('/api/admin/versions/{version}/question-sources')
    def question_sources(version:str,query:str='',page:int=1,ids:str|None=None,session=Depends(user)):
        from qa_drafts import sources
        if len(query)>200 or ids and len(ids)>5000:raise HTTPException(422,'Bộ lọc quá dài.')
        try:return sources(store,version,query,page,ids.split(',') if ids is not None else None)
        except ValueError as exc:raise HTTPException(409,str(exc))
    @api.post('/api/admin/versions/{version}/confirm')
    def confirm_version(version:str,data:Confirmation,session=Depends(user)):
        from kb_lifecycle import confirm
        try: confirm(store,version,session['ten_dang_nhap'],**data.model_dump())
        except ValueError as exc: raise HTTPException(409,str(exc))
        return {'confirmed':True,'published':False}
    @api.post('/api/admin/versions/{version}/confirm-source-rights')
    def confirm_source_rights_route(version:str,data:SourceRightsConfirmation,session=Depends(user)):
        from kb_lifecycle import confirm_source_rights
        try: confirm_source_rights(store,version,session['ten_dang_nhap'],
            allow_storage=data.allow_storage,allow_chunking=data.allow_chunking,
            allow_vectorization=data.allow_vectorization,allow_quoting=data.allow_quoting,basis=data.basis)
        except ValueError as exc: raise HTTPException(409,str(exc))
        return {'rights_confirmed':True,'published':False}
    @api.post('/api/admin/versions/{version}/preview')
    async def preview_version(version:str,data:Publication,session=Depends(user)):
        from kb_lifecycle import preview_answers
        import httpx
        try:
            if work_lock.locked(): raise HTTPException(409,'Một kiểm định/lập chỉ mục đang chạy; đợi hoàn tất rồi thử lại.')
            device_factory=gpu_session_factory() if data.use_gpu_embedding else None
            async with work_lock: return await preview_answers(store,version,session['ten_dang_nhap'],data.report_hash,indexer=kb_indexer,llm=preview_llm,device_session_factory=device_factory)
        except ValueError as exc: raise HTTPException(409,str(exc))
        except ModelDeviceSessionError as exc: raise HTTPException(409,'Không thể dành GPU an toàn cho embedding ('+str(exc)+').') from None
        except httpx.HTTPError: raise HTTPException(503,'Chưa tạo đủ câu trả lời kiểm định; kiểm tra embedding/Qdrant/LM Studio.')
    @api.post('/api/admin/versions/{version}/publish')
    async def publish_version(version:str,data:Publication,session=Depends(user)):
        from kb_lifecycle import publish
        import httpx
        try:
            if work_lock.locked(): raise HTTPException(409,'Một kiểm định/lập chỉ mục đang chạy; đợi hoàn tất rồi thử lại.')
            device_factory=gpu_session_factory() if data.use_gpu_embedding else None
            async with work_lock: return await publish(store,version,session['ten_dang_nhap'],data.report_hash,indexer=kb_indexer,device_session_factory=device_factory)
        except ValueError as exc: raise HTTPException(409,str(exc))
        except ModelDeviceSessionError as exc: raise HTTPException(409,'Không thể dành GPU an toàn cho embedding ('+str(exc)+').') from None
        except httpx.HTTPError: raise HTTPException(503,'Lập chỉ mục chưa hoàn tất; phiên bản đang phục vụ được giữ nguyên.')
    @api.post('/api/admin/versions/{version}/revoke')
    def revoke_version(version:str,data:Reason,session=Depends(user)):
        from kb_lifecycle import revoke
        try: affected=revoke(store,version,session['ten_dang_nhap'],data.reason)
        except ValueError as exc: raise HTTPException(409,str(exc))
        return {'revoked':True,'affected_versions':affected}
    @api.post('/api/admin/jobs',status_code=202)
    async def upload(file:UploadFile,metadata:str=Form(...),mode:str=Form('auto'),session=Depends(user)):
        if mode not in ('auto','off','force','fast'): raise HTTPException(422,'Chế độ OCR không hợp lệ.')
        try:
            source = json.loads(metadata); validate_source(source)
        except (ValueError,TypeError) as exc: raise HTTPException(422,str(exc))
        filename = Path(file.filename or 'tai-lieu.pdf').name[:200]
        if not filename.lower().endswith('.pdf'): raise HTTPException(422,'Chọn tài liệu PDF.')
        identifier = uuid4(); folder = runtime/str(identifier); folder.mkdir()
        path = folder/'source.pdf'; size = 0; digest = hashlib.sha256()
        try:
            with path.open('wb') as stream:
                while chunk := await file.read(256*1024):
                    size += len(chunk)
                    if size>30*1024*1024: raise HTTPException(413,'Giới hạn mỗi PDF là 30 MB.')
                    stream.write(chunk); digest.update(chunk)
            with path.open('rb') as stream:
                if not stream.read(1024).lstrip().startswith(b'%PDF-'): raise HTTPException(422,'Tệp không có định dạng PDF hợp lệ.')
            # Fast mode: see admin_worker.process_one.
            if mode=='fast': (folder/'fast').touch()
            def persist_upload():
                with store.connect() as db:
                    db.execute('INSERT INTO tac_vu_nhap_tai_lieu(ma_tac_vu,ten_tap_tin,ma_bam_pdf,thong_tin_nguon,che_do_ocr,nguoi_tao) VALUES (%s,%s,%s,%s,%s,%s)',
                        (identifier,filename,digest.hexdigest(),Jsonb(source),'off' if mode=='fast' else mode,session['ten_dang_nhap']))
                    store.audit(db,session['ten_dang_nhap'],'nhap_pdf',identifier,{'sha256':digest.hexdigest(),'bytes':size})
            await asyncio.to_thread(persist_upload)
        except Exception:
            path.unlink(missing_ok=True); (folder/'fast').unlink(missing_ok=True); folder.rmdir(); raise
        finally: await file.close()
        return {'id':str(identifier),'status':'cho_xu_ly'}
    def find(identifier):
        job = store.job(identifier)
        if not job: raise HTTPException(404,'Không tìm thấy tài liệu.')
        return job
    @api.get('/api/admin/jobs/{identifier}')
    def detail(identifier:UUID,session=Depends(user)):
        job=attach_progress(find(identifier))
        job['corrections']=store.edits(identifier,job['ma_bam_ket_qua']) if job['ma_bam_ket_qua'] else []
        from kb_pipeline import digest
        job['correction_hash']=digest(job['corrections'])
        from page_review import prepare_view
        import demo_kb
        return prepare_view(store,job)|{'demo_published':demo_kb.is_published(job['ma_tac_vu'])}
    @api.post('/api/admin/jobs/{identifier}/demo-publish')
    async def demo_publish(identifier:UUID,session=Depends(user)):
        import demo_kb
        from page_review import prepare_view
        job=await asyncio.to_thread(find,identifier)
        if not job['ket_qua']: raise HTTPException(409,'Tài liệu chưa parse xong.')
        # Apply page decisions so excluded pages stay out and recovered pages go in.
        job=await asyncio.to_thread(prepare_view,store,job)
        try: count=await demo_kb.publish(job,session['ten_dang_nhap'])
        except ValueError as exc: raise HTTPException(409,str(exc))
        return {'chunks':count}
    @api.post('/api/admin/jobs/{identifier}/demo-remove')
    async def demo_remove(identifier:UUID,session=Depends(user)):
        import demo_kb
        return {'chunks':await demo_kb.remove(identifier)}
    @api.post('/api/admin/jobs/{identifier}/pages/decision')
    def page_decision(identifier:UUID,data:PageDecision,session=Depends(user)):
        from page_review import decide_pages
        try:decide_pages(store,identifier,session['ten_dang_nhap'],data.report_hash,data.preparation_hash,data.pages,data.action,data.reason)
        except ValueError as exc:raise HTTPException(409,str(exc))
        return detail(identifier,session)
    @api.post('/api/admin/jobs/{identifier}/pages/{number}/recover',status_code=202)
    def page_recovery(identifier:UUID,number:int,data:PageRecovery,session=Depends(user)):
        from page_review import queue_page
        try:task=queue_page(store,identifier,session['ten_dang_nhap'],data.report_hash,data.preparation_hash,number,data.kind,data.mode,data.text,data.reason)
        except ValueError as exc:raise HTTPException(409,str(exc))
        return {'task':str(task),'status':'cho_xu_ly'}
    @api.get('/api/admin/jobs/{identifier}/page-tasks/{task_id}')
    def page_task(identifier:UUID,task_id:UUID,session=Depends(user)):
        from kb_pipeline import digest
        find(identifier)
        with store.connect() as db:
            task=db.execute('SELECT * FROM tac_vu_phuc_hoi_trang WHERE ma_tac_vu=%s AND ma_tac_vu_trang=%s',(identifier,task_id)).fetchone()
        if not task:raise HTTPException(404,'Không tìm thấy tác vụ trang.')
        result=task['ket_qua']
        return {'id':str(task_id),'page':task['so_trang'],'status':task['trang_thai'],'error':task['thong_bao_loi'],
                'result':result,'result_hash':digest(result) if result else None}
    @api.post('/api/admin/jobs/{identifier}/page-tasks/{task_id}/accept')
    def accept_recovery(identifier:UUID,task_id:UUID,data:PageAcceptance,session=Depends(user)):
        from page_review import accept_page
        try:accept_page(store,identifier,task_id,session['ten_dang_nhap'],data.report_hash,data.preparation_hash,data.result_hash,data.checked)
        except ValueError as exc:raise HTTPException(409,str(exc))
        return detail(identifier,session)
    @api.put('/api/admin/jobs/{identifier}/selection')
    def selected_chunks(identifier:UUID,data:Selection,session=Depends(user)):
        from page_review import save_selection
        try:hash=save_selection(store,identifier,data.report_hash,data.preparation_hash,data.selection_hash,data.policy)
        except ValueError as exc:raise HTTPException(409,str(exc))
        return {'selection_hash':hash,'saved':True}
    @api.put('/api/admin/jobs/{identifier}/chunks/{index}/correction')
    async def correct(identifier:UUID,index:int,data:Correction,session=Depends(user)):
        job=await asyncio.to_thread(find,identifier)
        try:
            if job['trang_thai'] not in ('cho_duyet','can_kiem_tra') or data.report_hash!=job['ma_bam_ket_qua'] or not job['ket_qua'] or not 0<=index<len(job['ket_qua']['chunks']):
                raise ValueError('Tài liệu hoặc đoạn đã thay đổi, hoặc đã tạo bản nháp.')
            if data.text is not None and len(data.reason.strip())<5:raise ValueError('Ghi lý do sửa ít nhất 5 ký tự.')
            count=await correction_tokens(data.text,job['thong_tin_nguon']['tieu_de']) if data.text is not None else 0
            await asyncio.to_thread(store.edit,identifier,session['ten_dang_nhap'],data.report_hash,index,data.text,data.reason,count,data.correction_hash)
        except ValueError as exc:raise HTTPException(409,str(exc))
        from kb_pipeline import digest
        edits=await asyncio.to_thread(store.edits,identifier,data.report_hash)
        return {'saved':True,'corrections':edits,'correction_hash':digest(edits)}
    @api.get('/api/admin/jobs/{identifier}/pdf')
    def pdf(identifier:UUID,session=Depends(user)):
        find(identifier)
        path = runtime/str(identifier)/'source.pdf'
        if not path.exists(): raise HTTPException(404,'Không còn tệp nguồn.')
        return FileResponse(path,media_type='application/pdf')
    @api.get('/api/admin/jobs/{identifier}/page/{number}')
    def source_page(identifier:UUID,number:int,session=Depends(user)):
        import pypdfium2 as pdfium
        find(identifier)
        folder=runtime/str(identifier); source=folder/'source.pdf'
        if not source.exists(): raise HTTPException(404,'Không còn tệp nguồn.')
        if not 1<=number<=500: raise HTTPException(404,'Trang không hợp lệ.')
        image=folder/f'source-page-{number}.png'
        with render_lock:
            if not image.exists():
                try:
                    with pdfium.PdfDocument(str(source)) as pdf:
                        if number>len(pdf): raise HTTPException(404,'Không có trang này.')
                        page=pdf[number-1]
                        try:
                            width,height=page.get_size()
                            temporary=image.with_suffix('.tmp')
                            page.render(scale=min(2,2400/max(width,height))).to_pil().save(temporary,format='PNG')
                            temporary.replace(image)
                        finally: page.close()
                except (pdfium.PdfiumError,ValueError,OSError): raise HTTPException(422,'Không hiển thị được trang; mở PDF gốc để kiểm tra.')
        return FileResponse(image,media_type='image/png')
    @api.post('/api/admin/jobs/{identifier}/review')
    def review(identifier:UUID,data:Review,session=Depends(user)):
        try:
            version = store.review(identifier,session['ten_dang_nhap'],data.report_hash,
                [c.model_dump() for c in data.choices],data.official,data.checked,data.note,purpose=data.purpose,correction_hash=data.correction_hash,preparation_hash=data.preparation_hash,selection_hash=data.selection_hash)
        except ValueError as exc: raise HTTPException(409,str(exc))
        return {'version':version,'status':'da_duyet','published':False}
    @api.get('/api/admin/jobs/{identifier}/candidate')
    def candidate(identifier:UUID,session=Depends(user)):
        from kb_release import build_candidate
        job = find(identifier)
        if job['trang_thai']!='da_duyet': raise HTTPException(409,'Duyệt tài liệu trước khi xuất để kiểm thử.')
        try:
            with store.connect() as db: body,manifest=build_candidate(db,job['ma_phien_ban'])
        except ValueError as exc: raise HTTPException(409,str(exc))
        buffer=io.BytesIO()
        with zipfile.ZipFile(buffer,'w',zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('kb.jsonl',body.encode())
            archive.writestr('manifest.json',json.dumps(manifest,ensure_ascii=False,indent=2).encode())
        return Response(buffer.getvalue(),media_type='application/zip',headers={'Content-Disposition':f'attachment; filename="{job["ma_phien_ban"]}.zip"'})
    @api.post('/api/admin/jobs/{identifier}/reject')
    def reject(identifier:UUID,data:Reason,session=Depends(user)):
        with store.connect() as db:
            row = db.execute("UPDATE tac_vu_nhap_tai_lieu SET trang_thai='tu_choi' WHERE ma_tac_vu=%s AND trang_thai IN ('cho_xu_ly','cho_duyet','can_kiem_tra','loi') RETURNING ma_tac_vu",(identifier,)).fetchone()
            if not row: raise HTTPException(409,'Không thể từ chối ở trạng thái hiện tại.')
            store.audit(db,session['ten_dang_nhap'],'tu_choi_tai_lieu',identifier,{'reason':data.reason})
        return {'ok':True}
    @api.post('/api/admin/jobs/{identifier}/retry')
    def retry(identifier:UUID,data:Retry,session=Depends(user)):
        if data.mode not in ('auto','off','force'): raise HTTPException(422,'Chế độ không hợp lệ.')
        with store.connect() as db:
            row = db.execute("UPDATE tac_vu_nhap_tai_lieu SET trang_thai='cho_xu_ly',che_do_ocr=%s,ket_qua=NULL,ma_bam_ket_qua=NULL,thong_bao_loi=NULL WHERE ma_tac_vu=%s AND trang_thai IN ('loi','can_kiem_tra','cho_duyet') RETURNING ma_tac_vu",(data.mode,identifier)).fetchone()
            if not row: raise HTTPException(409,'Không thể xử lý lại tài liệu đã duyệt hoặc đang xử lý.')
            (runtime/str(identifier)/'fast').unlink(missing_ok=True)
            store.audit(db,session['ten_dang_nhap'],'xu_ly_lai',identifier,{'mode':data.mode})
        return {'ok':True}
    return api

app = create_admin() if os.environ.get('DATABASE_URL') else FastAPI()
