"""Real datn manual chunking and single-page Docling recovery, isolated DB only."""
import json,os,subprocess,tempfile
from pathlib import Path
from uuid import uuid4
import psycopg
from psycopg.conninfo import make_conninfo
from fastapi.testclient import TestClient
from admin_app import create_admin
from admin_store import AdminStore,ROOT,password_hash
from admin_worker import process_one
from test_admin import SOURCE,ORIGIN,fixture_parser,login,upload

def run():
    dsn=os.environ['DATABASE_URL'];schema='kiem_thu_trang_'+uuid4().hex
    with psycopg.connect(dsn) as db:db.execute(psycopg.sql.SQL('CREATE SCHEMA {}').format(psycopg.sql.Identifier(schema)))
    scoped=make_conninfo(dsn,options='-c search_path='+schema)
    try:
        with tempfile.TemporaryDirectory(prefix='page-recovery-') as directory:
            runtime=Path(directory);store=AdminStore(scoped);store.initialize()
            with store.connect() as db:db.execute('INSERT INTO quan_tri_vien VALUES (%s,%s,TRUE,now())',('fixture',password_hash('engineering-fixture-only')))
            client=TestClient(create_admin(store,runtime));headers=login(client);identifier=upload(client,headers)
            assert process_one(store,runtime,fixture_parser)
            worker=runtime/'worker.py'
            worker.write_text("import sys,os\nfrom pathlib import Path\nsys.path.insert(0,str(Path.cwd()))\nfrom admin_store import AdminStore\nfrom page_worker import process_page\nassert process_page(AdminStore(os.environ['DATABASE_URL']),Path(os.environ['PAGE_SMOKE_RUNTIME']))\n",encoding='utf-8')
            env=os.environ.copy();env.update(DATABASE_URL=scoped,PAGE_SMOKE_RUNTIME=directory,
                DOCLING_DEVICE=os.environ.get('PAGE_SMOKE_DOCLING_DEVICE','cuda'))
            outputs=[]
            for kind,text,mode in [('nhap_tay','Kiểm thử kỹ thuật phi y khoa. Nội dung tiếng Việt được chia tự động, giữ trang nguồn và vị trí chữ. '*80,'auto'),('trich_lai',None,'off')]:
                job=client.get('/api/admin/jobs/'+identifier).json()
                response=client.post('/api/admin/jobs/'+identifier+'/pages/1/recover',headers=headers,json={'report_hash':job['ma_bam_ket_qua'],'preparation_hash':job['preparation_hash'],'kind':kind,'text':text,'mode':mode,'reason':'Engineering fixture: verify real worker only.'})
                assert response.status_code==202
                task=response.json()['task']
                process=subprocess.run([__import__('os').environ.get('DATN_PYTHON',__import__('sys').executable),str(worker)],cwd=ROOT,env=env,capture_output=True,timeout=180)
                assert process.returncode==0,'Real worker failed'
                result=client.get('/api/admin/jobs/'+identifier+'/page-tasks/'+task).json()
                assert result['status']=='san_sang',result.get('error')
                report=result['result'];assert report['chunks'] and not report['issues']
                assert all({p['page_no'] for p in c['provenance']}=={1} for c in report['chunks'])
                assert all(c['tokens']<=1024 for c in report['chunks'])
                assert not client.get('/api/admin/jobs/'+identifier).json()['page_decisions']
                outputs.append({'kind':kind,'chunks':len(report['chunks']),'automatic_accept':False})
            print(json.dumps({'real_datn_worker':True,'isolated_schema':True,'tasks':outputs}))
    finally:
        with psycopg.connect(dsn) as db:db.execute(psycopg.sql.SQL('DROP SCHEMA {} CASCADE').format(psycopg.sql.Identifier(schema)))

if __name__=='__main__':
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env');run()
