"""Real PostgreSQL, isolated schemas; engineering fixtures never published."""
import json
import os
from pathlib import Path
from uuid import uuid4
import pytest
import psycopg
from psycopg.conninfo import make_conninfo
from psycopg.types.json import Jsonb
from fastapi.testclient import TestClient
from admin_store import AdminStore,ROOT,password_hash
from admin_app import create_admin
from admin_worker import process_one,worker_loop
from kb_pipeline import digest

pytestmark = pytest.mark.skipif(os.environ.get('RUN_DATABASE_TESTS')!='1',reason='Requires real PostgreSQL')
SOURCE = {'tieu_de':'KIỂM THỬ PHI Y KHOA','don_vi_phat_hanh':'Engineering fixture',
    'url':'https://example.org/engineering-fixture.pdf','nam':2026,'ngay_truy_cap':'2026-10-07'}
ORIGIN = 'http://127.0.0.1:8767'

@pytest.fixture
def environment(tmp_path):
    schema = 'kiem_thu_admin_'+uuid4().hex
    dsn = os.environ['DATABASE_URL']
    with psycopg.connect(dsn) as db:
        db.execute(psycopg.sql.SQL('CREATE SCHEMA {}').format(psycopg.sql.Identifier(schema)))
    store = AdminStore(make_conninfo(dsn,options='-c search_path='+schema))
    store.initialize()
    with store.connect() as db:
        db.execute('INSERT INTO quan_tri_vien VALUES (%s,%s,TRUE,now())',('fixture',password_hash('engineering-fixture-only')))
        db.execute("INSERT INTO benh VALUES ('fixture','fixture','Nhãn phi y khoa',0,FALSE)")
    client = TestClient(create_admin(store,tmp_path))
    yield store,client,tmp_path
    with psycopg.connect(dsn) as db:
        db.execute(psycopg.sql.SQL('DROP SCHEMA {} CASCADE').format(psycopg.sql.Identifier(schema)))

def login(client):
    result = client.post('/api/admin/login',json={'username':'fixture','password':'engineering-fixture-only'},headers={'Origin':ORIGIN})
    assert result.status_code==200
    cookie = result.headers['set-cookie'].lower()
    assert 'httponly' in cookie and 'samesite=strict' in cookie
    return {'Origin':ORIGIN,'X-CSRF-Token':result.json()['csrf']}

def test_admin_lifespan_starts_and_recovers_question_queue(environment):
    store,_,runtime=environment
    with TestClient(create_admin(store,runtime)) as client:
        assert client.get('/').status_code==200
        assert client.get('/health').json()=={'status':'ok','service':'document-admin'}

def test_admin_rejects_oversized_multipart_before_auth_or_spooling(environment):
    _,client,_=environment
    result=client.post('/api/admin/jobs',headers={
        'Content-Type':'multipart/form-data; boundary=fixture',
        'Content-Length':str(32*1024*1024+1),
    })
    assert result.status_code==413
    assert 'vượt giới hạn' in result.json()['detail']

def upload(client,headers,filename='routes.pdf'):
    result = client.post('/api/admin/jobs',headers=headers,data={'metadata':json.dumps(SOURCE),'mode':'auto'},
        files={'file':(filename,(ROOT/'ocr/fixtures'/filename).read_bytes(),'application/pdf')})
    assert result.status_code==202, result.text
    return result.json()['id']

def fixture_parser(pdf,output,mode,source):
    filename = 'layout' if pdf.read_bytes()==(ROOT/'ocr/fixtures/layout.pdf').read_bytes() else 'benchmark'
    report = json.loads((ROOT/'ocr/output'/filename/'document.json').read_text(encoding='utf-8'))
    report['source'] = source
    output.mkdir(parents=True,exist_ok=True)
    (output/'document.json').write_text(json.dumps(report,ensure_ascii=False),encoding='utf-8')
    return report,False

def review_data(job):
    return {'report_hash':job['ma_bam_ket_qua'],'choices':[{'index':0,'class_id':'fixture','section':'overview'}],
        'official':True,'checked':True,'note':'Engineering fixture source and offsets checked; not medical evidence.'}

def test_auth_cookie_origin_csrf_and_logout(environment):
    _,client,_ = environment
    assert client.get('/api/admin/jobs').status_code==401
    assert client.post('/api/admin/login',json={'username':'fixture','password':'engineering-fixture-only'}).status_code==403
    headers = login(client)
    assert client.get('/api/admin/me').status_code==200
    assert client.post('/api/admin/logout',headers={'Origin':ORIGIN},json={}).status_code==403
    assert client.post('/api/admin/logout',headers={**headers,'Origin':'https://evil.example'},json={}).status_code==403
    assert client.post('/api/admin/logout',headers=headers,json={}).status_code==200
    assert client.get('/api/admin/me').status_code==401

def test_import_review_transaction_provenance_and_stale_hash(environment):
    store,client,runtime = environment; headers=login(client); identifier=upload(client,headers)
    assert process_one(store,runtime,fixture_parser)
    job = client.get('/api/admin/jobs/'+identifier).json()
    assert job['trang_thai']=='cho_duyet'
    image=client.get('/api/admin/jobs/'+identifier+'/page/1')
    assert image.status_code==200 and image.content.startswith(b'\x89PNG')
    assert client.get('/api/admin/jobs/'+identifier+'/page/999').status_code==404
    data = review_data(job)
    assert client.post('/api/admin/jobs/'+identifier+'/review',headers=headers,json={**data,'report_hash':'0'*64}).status_code==409
    assert client.post('/api/admin/jobs/'+identifier+'/review',headers=headers,json={**data,'official':False}).status_code==409
    result = client.post('/api/admin/jobs/'+identifier+'/review',headers=headers,json=data)
    assert result.status_code==200 and result.json()['published'] is False
    candidate = client.get('/api/admin/jobs/'+identifier+'/candidate')
    assert candidate.status_code==200
    import io, zipfile
    with zipfile.ZipFile(io.BytesIO(candidate.content)) as archive:
        manifest=json.loads(archive.read('manifest.json'))
        exported=json.loads(archive.read('kb.jsonl').splitlines()[0])
        assert manifest['qa_validated'] is False and manifest['retrieval_threshold'] is None
        assert exported['pages']==[1] and exported['publisher']==SOURCE['don_vi_phat_hanh']
        assert exported['provenance']['source']==SOURCE
    assert client.post('/api/admin/jobs/'+identifier+'/review',headers=headers,json=data).status_code==409
    with store.connect() as db:
        chunk = db.execute('SELECT * FROM doan_kien_thuc').fetchone()
        assert chunk['da_duyet'] and chunk['nguoi_duyet']=='fixture'
        assert chunk['vi_tri_nguon']['pages'][0]['page_no']==1
        assert db.execute('SELECT da_kiem_tra FROM phien_ban_kho_kien_thuc').fetchone()['da_kiem_tra'] is False
        assert db.execute("SELECT count(*) AS n FROM nhat_ky_quan_tri WHERE hanh_dong='duyet_tai_lieu'").fetchone()['n']==1

def test_empty_table_blocks_review_and_reject_is_audited(environment):
    store,client,runtime = environment; headers=login(client); identifier=upload(client,headers,'layout.pdf')
    assert process_one(store,runtime,fixture_parser)
    job = client.get('/api/admin/jobs/'+identifier).json()
    assert job['trang_thai']=='can_kiem_tra'
    assert client.post('/api/admin/jobs/'+identifier+'/review',headers=headers,json=review_data(job)).status_code==409
    assert client.post('/api/admin/jobs/'+identifier+'/reject',headers=headers,json={'reason':'Fixture scan table structure unavailable.'}).status_code==200
    assert client.get('/api/admin/jobs/'+identifier).json()['trang_thai']=='tu_choi'
    with store.connect() as db: assert db.execute('SELECT count(*) AS n FROM doan_kien_thuc').fetchone()['n']==0

def test_rag_document_review_without_disease_class_and_over_1000_chunks(environment,monkeypatch):
    store,client,runtime=environment;headers=login(client);identifier=upload(client,headers)
    def many_chunks(pdf,output,mode,source):
        report,_=fixture_parser(pdf,output,mode,source)
        import copy
        usable=next(c for c in report['chunks'] if c.get('label') not in ('page_header','page_footer','section_header') and len(c['text'])>=10)
        report['chunks']=[copy.deepcopy(usable) for _ in range(1001)]
        (output/'document.json').write_text(json.dumps(report),encoding='utf-8')
    assert process_one(store,runtime,many_chunks)
    job=client.get('/api/admin/jobs/'+identifier).json()
    data={**review_data(job),'purpose':'rag','choices':[{'index':i,'class_id':None,'section':'general'} for i in range(1001)]}
    # RAG rejects classifier metadata rather than inventing a catch-all disease.
    assert client.post('/api/admin/jobs/'+identifier+'/review',headers=headers,json={**data,'choices':[{'index':0,'class_id':'fixture','section':'overview'}]}).status_code==409
    result=client.post('/api/admin/jobs/'+identifier+'/review',headers=headers,json=data)
    assert result.status_code==200,result.text
    assert result.json()['published'] is False
    from kb_release import build_candidate
    import kb_pipeline
    original_digest=kb_pipeline.digest;document_hash_calls=[]
    def counted_digest(value):
        if isinstance(value,dict) and 'muc' in value and 'ma_tac_vu' in value:document_hash_calls.append(1)
        return original_digest(value)
    monkeypatch.setattr(kb_pipeline,'digest',counted_digest)
    with store.connect() as db:
        body,manifest=build_candidate(db,result.json()['version'])
        assert len(document_hash_calls)==1
        assert manifest['chunk_count']==1001 and manifest['qa_validated'] is False
        chunks=[json.loads(line) for line in body.splitlines()]
        assert all(c['class_id'] is None and c['section']=='general' for c in chunks)
        assert all(c['pages']==[1] and c['provenance']['source']==SOURCE for c in chunks)
        assert db.execute('SELECT ma_benh FROM tai_lieu').fetchone()['ma_benh'] is None
        assert db.execute('SELECT count(*) AS n FROM benh').fetchone()['n']==1
        audit=db.execute("SELECT chi_tiet FROM nhat_ky_quan_tri WHERE hanh_dong='duyet_tai_lieu'").fetchone()['chi_tiet']
        assert audit['purpose']=='rag' and audit['review_scope']=='document'

def test_tampered_pdf_fails_worker_and_retry_clears_old_result(environment):
    store,client,runtime = environment; headers=login(client); identifier=upload(client,headers)
    with (runtime/identifier/'source.pdf').open('ab') as file: file.write(b'corruption')
    assert process_one(store,runtime,fixture_parser)
    job = client.get('/api/admin/jobs/'+identifier).json()
    assert job['trang_thai']=='loi' and job['ket_qua'] is None
    assert client.post('/api/admin/jobs/'+identifier+'/retry',headers=headers,json={'mode':'force'}).status_code==200
    job = client.get('/api/admin/jobs/'+identifier).json()
    assert job['trang_thai']=='cho_xu_ly' and job['ma_bam_ket_qua'] is None

def test_rag_select_all_includes_headers_and_short_text(environment):
    store,client,runtime=environment;headers=login(client);identifier=upload(client,headers)
    def parse(pdf,output,mode,source):
        report,_=fixture_parser(pdf,output,mode,source)
        labels=['section_header','page_header','page_footer','text']
        texts=['ABC','Title','1','Body']
        report['blocks']=[{'id':i,'text':text,'label':labels[i],'route':'native','needs_review':False,'provenance':[{'page_no':1}]} for i,text in enumerate(texts)]
        report['chunks']=[{'block_id':i,'text':b['text'],'start':0,'end':len(b['text']),'tokens':2,'label':b['label'],'needs_review':False,'provenance':b['provenance']} for i,b in enumerate(report['blocks'])]
        report['issues']=[];report['empty_pages_requiring_review']=[]
        (output/'document.json').write_text(json.dumps(report),encoding='utf-8')
    assert process_one(store,runtime,parse)
    job=client.get('/api/admin/jobs/'+identifier).json()
    assert job['quality']['eligible_chunks']==4
    data={**review_data(job),'purpose':'rag','choices':[{'index':i,'class_id':None,'section':'general'} for i in range(4)]}
    response=client.post('/api/admin/jobs/'+identifier+'/review',headers=headers,json=data)
    assert response.status_code==200,response.text
    from kb_release import build_candidate
    with store.connect() as db:
        body,manifest=build_candidate(db,response.json()['version'])
        assert manifest['chunk_count']==4
        assert {json.loads(line)['text'] for line in body.splitlines()}=={'ABC','Title','1','Body'}

def test_correction_persists_original_restore_stale_guard_and_candidate(environment,monkeypatch):
    store,client,runtime=environment;headers=login(client);identifier=upload(client,headers)
    assert process_one(store,runtime,fixture_parser)
    job=client.get('/api/admin/jobs/'+identifier).json();original=job['ket_qua']['chunks'][0]['text']
    async def token_count(text,title):return 20
    monkeypatch.setattr('admin_app.correction_tokens',token_count)
    url='/api/admin/jobs/'+identifier+'/chunks/0/correction'
    data={'report_hash':job['ma_bam_ket_qua'],'correction_hash':job['correction_hash'],'text':'Nội dung fixture được sửa đúng dấu tiếng Việt.','reason':'Engineering correction fixture only.'}
    assert client.put(url,json=data,headers={'Origin':ORIGIN}).status_code==403
    result=client.put(url,json=data,headers=headers)
    assert result.status_code==200,result.text
    edited=client.get('/api/admin/jobs/'+identifier).json()
    assert edited['ket_qua']['chunks'][0]['text']==original
    assert edited['ma_bam_ket_qua']==job['ma_bam_ket_qua']
    assert edited['corrections'][0]['noi_dung_sua']==data['text']
    assert client.put(url,json=data,headers=headers).status_code==409
    # Restore is authenticated, source-bound, and does not need tokenizer service.
    restored=client.put(url,json={'report_hash':job['ma_bam_ket_qua'],'correction_hash':edited['correction_hash'],'text':None},headers=headers)
    assert restored.status_code==200 and restored.json()['corrections']==[]
    result=client.put(url,json=data,headers=headers);assert result.status_code==200
    edited=client.get('/api/admin/jobs/'+identifier).json()
    review={**review_data(job),'purpose':'rag','choices':[{'index':0,'class_id':None,'section':'general'}]}
    assert client.post('/api/admin/jobs/'+identifier+'/review',headers=headers,json=review).status_code==409
    review['correction_hash']=edited['correction_hash']
    result=client.post('/api/admin/jobs/'+identifier+'/review',headers=headers,json=review)
    assert result.status_code==200,result.text
    from kb_release import build_candidate
    with store.connect() as db:
        body,manifest=build_candidate(db,result.json()['version']);chunk=json.loads(body.splitlines()[0])
        assert chunk['text']==data['text'] and chunk['so_token']==20
        assert chunk['provenance']['correction']['original_text']==original
        assert chunk['provenance']['correction']['reason']==data['reason']
        assert chunk['pages']==[1] and manifest['qa_validated'] is False
        assert db.execute("SELECT count(*) AS n FROM nhat_ky_quan_tri WHERE hanh_dong='sua_loi_trich_xuat'").fetchone()['n']==2
    assert client.put(url,json=data,headers=headers).status_code==409

def test_correction_rejects_excessive_tokens_without_saving(environment,monkeypatch):
    store,client,runtime=environment;headers=login(client);identifier=upload(client,headers)
    assert process_one(store,runtime,fixture_parser)
    job=client.get('/api/admin/jobs/'+identifier).json()
    async def too_long(text,title):return 2000
    monkeypatch.setattr('admin_app.correction_tokens',too_long)
    response=client.put('/api/admin/jobs/'+identifier+'/chunks/0/correction',headers=headers,json={'report_hash':job['ma_bam_ket_qua'],'text':'Engineering fixture over token budget.','reason':'Token boundary fixture.'})
    assert response.status_code==409
    assert client.get('/api/admin/jobs/'+identifier).json()['corrections']==[]

def test_invalid_source_and_pdf_leave_no_orphan_file(environment):
    _,client,runtime = environment; headers=login(client)
    result = client.post('/api/admin/jobs',headers=headers,data={'metadata':json.dumps(SOURCE)},files={'file':('fake.pdf',b'not a pdf','application/pdf')})
    assert result.status_code==422 and not list(runtime.iterdir())
    result = client.post('/api/admin/jobs',headers=headers,data={'metadata':json.dumps({**SOURCE,'url':'javascript:alert(1)'})},files={'file':('fake.pdf',b'%PDF-test','application/pdf')})
    assert result.status_code==422 and not list(runtime.iterdir())

def test_worker_recovers_interrupted_job_after_temporary_database_outage(environment,monkeypatch):
    store,client,runtime=environment;headers=login(client);identifier=upload(client,headers)
    with store.connect() as db:
        db.execute("UPDATE tac_vu_nhap_tai_lieu SET trang_thai='dang_xu_ly' WHERE ma_tac_vu=%s",(identifier,))
    original=store.connect;calls=0;delays=[]
    def reconnect():
        nonlocal calls
        calls+=1
        if calls==1: raise psycopg.OperationalError('simulated temporary database outage')
        return original()
    parses=[]
    def counted_parser(*args):
        parses.append(args[0])
        return fixture_parser(*args)
    def wait(seconds):
        delays.append(seconds)
        if seconds==2: raise StopIteration()
    monkeypatch.setattr(store,'connect',reconnect)
    with pytest.raises(StopIteration):
        worker_loop(store,runtime,wait=wait,process=lambda s,r:process_one(s,r,counted_parser))
    assert delays==[5,2]
    assert client.get('/api/admin/jobs/'+identifier).json()['trang_thai']=='cho_duyet'
    assert len(parses)==1

def test_busy_parser_keeps_document_queued_instead_of_marking_failed(environment):
    from ocr.parse_pdf import ParserBusyError
    store,client,runtime=environment;headers=login(client);identifier=upload(client,headers)
    def busy(*args):raise ParserBusyError('Engineering fixture: parser is occupied')
    assert process_one(store,runtime,busy) is False
    job=store.job(identifier)
    assert job['trang_thai']=='cho_xu_ly' and job['thong_bao_loi'] is None
    assert process_one(store,runtime,fixture_parser)
    assert store.job(identifier)['trang_thai']=='cho_duyet'

def test_parser_timeout_marks_job_failed_with_actionable_message(environment,monkeypatch):
    from admin_worker import ParserExecutionTimeout
    store,client,runtime=environment;headers=login(client);identifier=upload(client,headers)
    def timeout(*args):raise ParserExecutionTimeout('engineering timeout fixture')
    monkeypatch.setattr('admin_worker.run_parser_isolated',timeout)
    assert process_one(store,runtime)
    job=client.get('/api/admin/jobs/'+identifier).json()
    assert job['trang_thai']=='loi' and job['ket_qua'] is None
    assert 'vượt giới hạn thời gian' in job['thong_bao_loi']
    assert 'checkpoint đã lưu' in job['thong_bao_loi']


def test_parser_memory_guard_marks_job_failed_without_leaking_parser_output(environment,monkeypatch):
    from admin_worker import ParserMemoryLimit
    store,client,runtime=environment;headers=login(client);identifier=upload(client,headers)
    def memory_limit(*args):raise ParserMemoryLimit('synthetic low-memory trigger')
    monkeypatch.setattr('admin_worker.run_parser_isolated',memory_limit)
    assert process_one(store,runtime)
    job=client.get('/api/admin/jobs/'+identifier).json()
    assert job['trang_thai']=='loi' and job['ket_qua'] is None
    assert 'RAM khả dụng xuống dưới 768 MiB' in job['thong_bao_loi']
    assert 'synthetic low-memory trigger' not in job['thong_bao_loi']

def test_admin_password_change_revokes_existing_sessions(environment):
    from admin_store import verify_password
    from infra.change_admin_password import change_password,retire_access_file
    from pathlib import Path
    store,_,_=environment
    token,_=store.login('fixture','engineering-fixture-only')
    assert token and store.session(token)
    revoked=change_password(store,'fixture','new-engineering-password-2026')
    assert revoked==1 and store.session(token) is None
    with store.connect() as db:
        row=db.execute('SELECT bam_mat_khau FROM quan_tri_vien WHERE ten_dang_nhap=%s',('fixture',)).fetchone()
        assert verify_password('new-engineering-password-2026',row['bam_mat_khau'])
        assert not verify_password('engineering-fixture-only',row['bam_mat_khau'])
        audit=db.execute("SELECT chi_tiet FROM nhat_ky_quan_tri WHERE hanh_dong='doi_mat_khau_admin'").fetchone()
        assert audit['chi_tiet']=={'sessions_revoked':1}
        assert 'new-engineering-password-2026' not in str(audit['chi_tiet'])
    bootstrap=Path(environment[2])/'temporary-bootstrap-credential.txt'
    bootstrap.write_text('synthetic secret fixture',encoding='utf-8')
    assert retire_access_file(bootstrap) and not bootstrap.exists()


def test_progress_is_authenticated_and_bound_to_source(environment):
    store,client,runtime=environment;headers=login(client);identifier=upload(client,headers)
    with store.connect() as db:
        db.execute("UPDATE tac_vu_nhap_tai_lieu SET trang_thai='dang_xu_ly' WHERE ma_tac_vu=%s",(identifier,))
    parsed=runtime/identifier/'parsed';parsed.mkdir()
    path=parsed/'progress.json'
    progress={'sha256':store.job(identifier)['ma_bam_pdf'],'completed_pages':8,'total_pages':474,
              'device':'cuda','phase':'extracting','private_debug':'never return'}
    path.write_text(json.dumps(progress),encoding='utf-8')
    response=client.get('/api/admin/jobs/'+identifier).json()['progress']
    assert response=={'completed_pages':8,'total_pages':474,'device':'cuda','phase':'extracting'}
    listing=client.get('/api/admin/jobs').json()['items']
    assert next(row for row in listing if row['ma_tac_vu']==identifier)['progress']==response
    progress.update(elapsed_seconds=92,updated_at=1234567890,
                    eta={'scope':'extraction','status':'estimated','lower_seconds':120,'upper_seconds':240})
    path.write_text(json.dumps(progress),encoding='utf-8')
    extended=client.get('/api/admin/jobs/'+identifier).json()['progress']
    assert extended['elapsed_seconds']==92
    assert extended['eta']=={'scope':'extraction','status':'estimated','lower_seconds':120,'upper_seconds':240}
    assert 'private_debug' not in extended
    progress['sha256']='0'*64;path.write_text(json.dumps(progress),encoding='utf-8')
    assert client.get('/api/admin/jobs/'+identifier).json()['progress'] is None
    assert next(row for row in client.get('/api/admin/jobs').json()['items'] if row['ma_tac_vu']==identifier)['progress'] is None
    path.write_text('{partial',encoding='utf-8')
    assert client.get('/api/admin/jobs/'+identifier).status_code==200
    client.post('/api/admin/logout',headers=headers,json={})
    assert client.get('/api/admin/jobs/'+identifier).status_code==401


def test_resource_metrics_require_admin_session(environment):
    from fastapi.testclient import TestClient
    store,_,runtime=environment
    class Monitor:
        calls=0
        def sample(self):
            self.calls+=1
            return {'sampled_at':'fixture','cpu':{'utilization_percent':None},'gpu':{'status':'unavailable','devices':[]}}
    monitor=Monitor();client=TestClient(create_admin(store,runtime,resource_monitor=monitor))
    assert client.get('/api/admin/resources').status_code==401 and monitor.calls==0
    headers=login(client)
    response=client.get('/api/admin/resources')
    assert response.status_code==200 and response.json()['gpu']['status']=='unavailable'
    assert response.headers['cache-control']=='no-store' and monitor.calls==1
    client.post('/api/admin/logout',headers=headers,json={})
    assert client.get('/api/admin/resources').status_code==401 and monitor.calls==1
