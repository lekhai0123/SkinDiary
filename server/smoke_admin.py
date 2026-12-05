"""Full native PDF -> real OCR worker -> reviewed candidate; isolated DB schema."""
import io,json,os,subprocess,zipfile
from uuid import uuid4
import psycopg
from psycopg.conninfo import make_conninfo
from fastapi.testclient import TestClient
from admin_app import create_admin,RUNTIME
from admin_store import AdminStore,ROOT,password_hash
from test_admin import SOURCE,ORIGIN

if __name__=='__main__':
    schema='kiem_thu_admin_smoke_'+uuid4().hex
    dsn=os.environ['DATABASE_URL']
    with psycopg.connect(dsn) as db: db.execute(psycopg.sql.SQL('CREATE SCHEMA {}').format(psycopg.sql.Identifier(schema)))
    scoped=make_conninfo(dsn,options='-c search_path='+schema)
    store=AdminStore(scoped);identifier=None
    try:
        store.initialize()
        with store.connect() as db:
            db.execute('INSERT INTO quan_tri_vien VALUES (%s,%s,TRUE,now())',('fixture',password_hash('engineering-fixture-only')))
            db.execute("INSERT INTO benh VALUES ('fixture','fixture','Nhãn phi y khoa',0,FALSE)")
        client=TestClient(create_admin(store,RUNTIME))
        response=client.post('/api/admin/login',headers={'Origin':ORIGIN},json={'username':'fixture','password':'engineering-fixture-only'})
        assert response.status_code==200
        headers={'Origin':ORIGIN,'X-CSRF-Token':response.json()['csrf']}
        source={**SOURCE,'tieu_de':'SMOKE TEST — PHI Y KHOA'}
        response=client.post('/api/admin/jobs',headers=headers,data={'metadata':json.dumps(source)},
            files={'file':('native.pdf',(ROOT/'ocr/fixtures/native.pdf').read_bytes(),'application/pdf')})
        assert response.status_code==202
        identifier=response.json()['id']
        script=ROOT/'infra/runtime/smoke-admin-worker.py'
        script.write_text("import sys,os\nfrom pathlib import Path\nsys.path.insert(0,str(Path.cwd()))\nfrom admin_worker import process_one\nfrom admin_store import AdminStore,ROOT\nassert process_one(AdminStore(os.environ['DATABASE_URL']),ROOT/'infra/runtime/admin-documents')\n",encoding='utf-8')
        env=os.environ.copy();env['DATABASE_URL']=scoped
        process=subprocess.run([str(ROOT/'ocr/.env/python.exe'),str(script)],cwd=ROOT,env=env,capture_output=True,timeout=240)
        assert process.returncode==0, 'Real worker process failed'
        job=client.get('/api/admin/jobs/'+identifier).json()
        assert job['trang_thai']=='cho_duyet',job['thong_bao_loi']
        choices=[{'index':i,'class_id':'fixture','section':'overview'} for i,c in enumerate(job['ket_qua']['chunks']) if len(c['text'])>=10]
        response=client.post('/api/admin/jobs/'+identifier+'/review',headers=headers,json={
            'report_hash':job['ma_bam_ket_qua'],'choices':choices,'official':True,'checked':True,
            'note':'Engineering smoke fixture only. Synthetic exact text and provenance compared; not a medical source.'})
        assert response.status_code==200,response.text
        response=client.get('/api/admin/jobs/'+identifier+'/candidate')
        assert response.status_code==200
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            manifest=json.loads(archive.read('manifest.json'))
            chunks=[json.loads(line) for line in archive.read('kb.jsonl').splitlines()]
            assert manifest['qa_validated'] is False and all(c['pages']==[1] for c in chunks)
        result={'scope':'isolated engineering schema; not published','pdf_upload':True,'real_docling_worker':True,
            'review_transaction':True,'exported_chunks':len(chunks),'citations_have_page':True,'qa_validated':False}
        (ROOT/'admin/SMOKE_RESULT.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
        print(json.dumps(result))
    finally:
        with psycopg.connect(dsn) as db: db.execute(psycopg.sql.SQL('DROP SCHEMA {} CASCADE').format(psycopg.sql.Identifier(schema)))
