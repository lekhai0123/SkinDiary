"""Isolated PostgreSQL lifecycle fixtures; no production or medical approval."""
import asyncio
import json
import os
import pytest
import httpx
from contextlib import asynccontextmanager
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from admin_app import create_admin
from kb_lifecycle import ActiveKnowledge, revoke
from kb_qa import assess
from kb_pipeline import MODEL, REVISION, digest
from app import create_app
from test_admin import environment, login, upload, fixture_parser, review_data
from admin_worker import process_one
from test_app import FakeLM

pytestmark=pytest.mark.skipif(os.environ.get('RUN_DATABASE_TESTS')!='1',reason='Requires real PostgreSQL')


async def fake_qa(path,suite,mode='dense',index_session_factory=None):
    manifest=json.loads((path/'manifest.json').read_text())
    identifier=json.loads((path/'kb.jsonl').read_text(encoding='utf-8').splitlines()[0])['id']
    rankings={s:[[(identifier,.8 if c['expected_ids'] else .2)] for c in suite[s]]
              for s in ('calibration','evaluation')}
    report=assess(suite,rankings)|{'version':manifest['version'],'kb_sha256':manifest['kb_sha256'],
        'suite_sha256':digest(suite),'embedding_model':MODEL,'embedding_revision':REVISION,'qa_validated':False}
    if index_session_factory:
        async with index_session_factory(): pass
    return report


async def fake_index(retriever): pass


def prepared(env,evaluator=fake_qa,indexer=fake_index,resource_monitor=None,model_device_session_factory=None):
    store,_,runtime=env
    client=TestClient(create_admin(store,runtime,qa_evaluator=evaluator,kb_indexer=indexer,
        resource_monitor=resource_monitor,model_device_session_factory=model_device_session_factory))
    headers=login(client); identifier=upload(client,headers)
    process_one(store,runtime,fixture_parser)
    job=client.get('/api/admin/jobs/'+identifier).json()
    version=client.post('/api/admin/jobs/'+identifier+'/review',headers=headers,json=review_data(job)).json()['version']
    with store.connect() as db: chunk=db.execute('SELECT ma_doan FROM doan_kien_thuc WHERE ma_phien_ban=%s',(version,)).fetchone()['ma_doan']
    suite={'schema_version':1,'reviewed_by':'fixture',**{s:[{'question':f'{s} yes {i}','expected_ids':[chunk]} for i in range(10)]+
        [{'question':f'{s} no {i}','expected_ids':[]} for i in range(10)] for s in ('calibration','evaluation')}}
    return store,client,headers,version,suite


def evaluated(env,**kwargs):
    store,client,headers,version,suite=prepared(env,**kwargs)
    response=client.post(f'/api/admin/versions/{version}/evaluate',headers=headers,json={'suite':suite})
    assert response.status_code==200,response.text
    item=client.get('/api/admin/versions').json()['items'][0]
    return store,client,headers,version,suite,item


def test_gpu_embedding_opt_in_passes_safe_index_session_to_evaluator(environment):
    entered=[]
    @asynccontextmanager
    async def device_session():
        entered.append('enter')
        yield
        entered.append('exit')
    store,client,headers,version,suite=prepared(environment,model_device_session_factory=device_session)
    response=client.post(f'/api/admin/versions/{version}/evaluate',headers=headers,
        json={'suite':suite,'use_gpu_embedding':True})
    assert response.status_code==200,response.text
    assert entered==['enter','exit']
    assert client.get('/api/admin/versions',headers=headers).json()['items'][0]['bao_cao']['retrieval_passed'] is True


def confirm(client,headers,version,item):
    # Rights attach to the exact source PDF versions, including each member of
    # a bundle. Synthetic fixtures have explicit permission only inside tests.
    current=next(i for i in client.get('/api/admin/versions',headers=headers).json()['items']
                 if i['ma_phien_ban']==version)
    sources=[m['ma_phien_ban_tai_lieu'] for m in current.get('members',[])] or [version]
    for source_version in sources:
        client.post(f'/api/admin/versions/{source_version}/confirm-source-rights',headers=headers,json={
            'allow_storage':True,'allow_chunking':True,'allow_vectorization':True,'allow_quoting':True,
            'basis':'Synthetic test fixture authored for automated engineering tests only.'})
    return client.post(f'/api/admin/versions/{version}/confirm',headers=headers,json={
        'report_hash':item['report_hash'],'source_checked':True,'answers_checked':True,
        'note':'Synthetic engineering fixture only; source, answer and refusal behavior checked.'})


def seed_preview(store,version):
    # A synthetic stored response fixture. Production can only generate these server-side.
    with store.connect() as db:
        row=db.execute('SELECT * FROM kiem_dinh_kien_thuc WHERE ma_phien_ban=%s',(version,)).fetchone()
        preview={'report_hash':digest(row['bao_cao']),'kb_sha256':row['ma_bam_kb'],
            'samples':[dict(case,response={'status':'answered' if case['expected_ids'] else 'refused',
                'citations':[{'id':i} for i in case['expected_ids']]}) for case in row['bo_cau_hoi']['evaluation']]}
        db.execute('UPDATE kiem_dinh_kien_thuc SET bao_cao_cau_tra_loi=%s WHERE ma_phien_ban=%s',(Jsonb(preview),version))


def test_rerank_policy_survives_preview_publish_and_active_read(environment):
    from reranking import retrieval_config
    config=retrieval_config('rerank');seen=[]
    async def evaluator(path,suite,mode):
        assert mode=='rerank'
        return (await fake_qa(path,suite))|{'retrieval_config':config}
    async def indexer(retriever): seen.append(retriever.config)
    store,client,headers,version,suite=prepared(environment,evaluator=evaluator,indexer=indexer)
    endpoint=f'/api/admin/versions/{version}'
    result=client.post(endpoint+'/evaluate',headers=headers,json={'suite':suite,'use_reranker':True})
    assert result.status_code==200 and result.json()['retrieval_config']==config
    item=client.get('/api/admin/versions').json()['items'][0]
    seed_preview(store,version)
    assert confirm(client,headers,version,item).status_code==200
    assert client.post(endpoint+'/publish',headers=headers,json={'report_hash':item['report_hash']}).status_code==200
    kb,retriever=ActiveKnowledge(store)()
    assert kb.retrieval_config==config and retriever.config==config and seen==[config]
    with store.connect() as db:
        row=db.execute('SELECT bao_cao FROM kiem_dinh_kien_thuc WHERE ma_phien_ban=%s',(version,)).fetchone()
        report=row['bao_cao'];report['retrieval_config']['revision']='tampered'
        db.execute('UPDATE kiem_dinh_kien_thuc SET bao_cao=%s WHERE ma_phien_ban=%s',(Jsonb(report),version))
    assert not ActiveKnowledge(store)()[0].validated


def test_resource_plan_is_authenticated_read_only_and_reports_bulk_gpu_threshold(environment):
    class Resources:
        ram_free=1024**3
        def sample(self):
            return {'ram':{'total_bytes':16*1024**3,'used_bytes':16*1024**3-self.ram_free},
                'gpu':{'status':'ok','devices':[{'name':'fixture GPU','memory_total_bytes':11*1024**3,'memory_used_bytes':8*1024**3}]}}
    resources=Resources()
    store,client,headers,version,_=prepared(environment,resource_monitor=resources)
    endpoint=f'/api/admin/versions/{version}/resource-plan'
    with TestClient(client.app) as anonymous:
        assert anonymous.get(endpoint).status_code==401
    response=client.get(endpoint,headers=headers)
    assert response.status_code==200,response.text
    plan=response.json()
    assert plan['version']==version and plan['chunk_count']>0
    assert plan['gpu_warning_threshold']==500
    assert plan['recommend_gpu_embedding']==(plan['chunk_count']>=500)
    assert isinstance(plan['gpu_indexing_available'],bool)
    assert plan['system_ram']['free_bytes']==1024**3
    assert plan['system_ram']['minimum_free_bytes_for_gpu_swap']==5*1024**3
    assert 'insufficient_system_memory' in plan['gpu_indexing_blockers']
    assert not plan['gpu_indexing_available']
    resources.ram_free=6*1024**3
    plan=client.get(endpoint,headers=headers).json()
    assert 'insufficient_system_memory' not in plan['gpu_indexing_blockers']
    assert plan['gpu_indexing_available']==('model_control_unavailable' not in plan['gpu_indexing_blockers'])
    assert set(plan['model_devices'])=={'embedding','reranker'}
    assert plan['benchmark_reference']['cpu_embedding_chunks']==8
    assert plan['benchmark_reference']['gpu_full_index_chunks']==7080
    with store.connect() as db:
        active=db.execute("SELECT ma_phien_ban FROM kho_kien_thuc_dang_dung WHERE ma_kho='chinh'").fetchone()
        assert active['ma_phien_ban'] is None


def test_confirm_publish_dynamic_read_and_revoke_audit(environment,monkeypatch):
    store,client,headers,version,suite,item=evaluated(environment)
    endpoint=f'/api/admin/versions/{version}'
    assert not ActiveKnowledge(store)()[0].validated
    assert client.post(endpoint+'/publish',headers=headers,json={'report_hash':item['report_hash']}).status_code==409
    assert confirm(client,headers,version,item).status_code==409
    seed_preview(store,version)
    assert confirm(client,headers,version,item).status_code==200
    assert not ActiveKnowledge(store)()[0].validated
    in_loop=[];connect=store.connect
    def guarded_connect():
        try:asyncio.get_running_loop();in_loop.append(True)
        except RuntimeError:in_loop.append(False)
        return connect()
    monkeypatch.setattr(store,'connect',guarded_connect)
    assert client.post(endpoint+'/publish',headers=headers,json={'report_hash':item['report_hash']}).status_code==200
    assert in_loop and not any(in_loop)
    assert client.post(endpoint+'/publish',headers=headers,json={'report_hash':item['report_hash']}).status_code==409
    assert client.post(endpoint+'/revoke',headers={'Origin':headers['Origin']},json={'reason':'Missing CSRF fixture.'}).status_code==403
    kb,vector=ActiveKnowledge(store)()
    assert kb.validated and vector.collection.startswith('kb_cong_bo_')
    backend=TestClient(create_app(llm=FakeLM(),knowledge_provider=ActiveKnowledge(store)))
    assert backend.get('/api/health').json()['kb_ready']
    assert backend.get('/api/diseases').json()['items'][0]['class_id']=='fixture'
    assert client.post(endpoint+'/evaluate',headers=headers,json={'suite':suite}).status_code==409
    assert client.post(endpoint+'/revoke',headers=headers,json={'reason':'Engineering fixture retired.'}).status_code==200
    assert not backend.get('/api/health').json()['kb_ready']
    assert backend.get('/api/diseases').json()['items']==[]
    assert client.post(endpoint+'/publish',headers=headers,json={'report_hash':item['report_hash']}).status_code==409
    with store.connect() as db:
        assert db.execute("SELECT count(*) AS n FROM nhat_ky_quan_tri WHERE hanh_dong IN ('cong_bo_kien_thuc','thu_hoi_kien_thuc')").fetchone()['n']==2


def test_publish_requires_explicit_hash_bound_source_rights_confirmation(environment):
    store,client,headers,version,suite,item=evaluated(environment)
    seed_preview(store,version)
    endpoint=f'/api/admin/versions/{version}'
    qa=client.post(endpoint+'/confirm',headers=headers,json={
        'report_hash':item['report_hash'],'source_checked':True,'answers_checked':True,
        'note':'Synthetic engineering fixture only; source, answer and refusal behavior checked.'})
    assert qa.status_code==200,qa.text
    publication={'report_hash':item['report_hash']}
    blocked=client.post(endpoint+'/publish',headers=headers,json=publication)
    assert blocked.status_code==409 and 'quyền' in blocked.json()['detail'].lower()
    assert not ActiveKnowledge(store)()[0].validated
    denied=client.post(endpoint+'/confirm-source-rights',headers=headers,json={
        'allow_storage':False,'allow_chunking':True,'allow_vectorization':True,'allow_quoting':True,
        'basis':'No authorization has been granted for storage or reuse.'})
    assert denied.status_code==409
    assert client.post(endpoint+'/publish',headers=headers,json=publication).status_code==409
    approved=client.post(endpoint+'/confirm-source-rights',headers=headers,json={
        'allow_storage':True,'allow_chunking':True,'allow_vectorization':True,'allow_quoting':True,
        'basis':'Synthetic fixture created locally for automated engineering validation only.'})
    assert approved.status_code==200,approved.text
    version_row=next(x for x in client.get('/api/admin/versions',headers=headers).json()['items'] if x['ma_phien_ban']==version)
    assert version_row['rights_ready'] is True
    assert client.post(endpoint+'/publish',headers=headers,json=publication).status_code==200


def test_end_to_end_engineering_fixture_upload_qa_preview_publish_chat_revoke(environment,monkeypatch):
    """Exercise the complete workflow without treating fixture text as medical evidence."""
    from vector_store import QdrantKnowledge
    import app as app_module

    store,_,runtime=environment
    admin=create_admin(store,runtime,qa_evaluator=fake_qa,kb_indexer=fake_index)
    client=TestClient(admin);headers=login(client);identifier=upload(client,headers)
    assert process_one(store,runtime,fixture_parser)
    job=client.get('/api/admin/jobs/'+identifier).json()
    reviewed=client.post('/api/admin/jobs/'+identifier+'/review',headers=headers,json=review_data(job))
    assert reviewed.status_code==200 and reviewed.json()['published'] is False
    version=reviewed.json()['version']

    with store.connect() as db:
        chunk=db.execute('SELECT ma_doan FROM doan_kien_thuc WHERE ma_phien_ban=%s',(version,)).fetchone()['ma_doan']
    suite={'schema_version':1,'reviewed_by':'fixture',**{
        name:[{'question':f'{name} yes {i}','expected_ids':[chunk]} for i in range(10)]+
             [{'question':f'{name} no {i}','expected_ids':[]} for i in range(10)]
        for name in ('calibration','evaluation')}}
    evaluated_response=client.post(f'/api/admin/versions/{version}/evaluate',headers=headers,json={'suite':suite})
    assert evaluated_response.status_code==200,evaluated_response.text
    item=client.get('/api/admin/versions').json()['items'][0]

    async def retrieve(self,question):
        return self.kb.chunks if ' yes ' in f' {question} ' else []
    class GroundedFixtureLM:
        model='engineering-fixture'
        async def answer(self,question,chunks):
            return [{'source_id':chunks[0].id,'quote':chunks[0].text}]
    monkeypatch.setattr(QdrantKnowledge,'retrieve',retrieve)
    monkeypatch.setattr(app_module,'LMStudio',lambda *_args,**_kwargs:GroundedFixtureLM())
    preview=client.post(f'/api/admin/versions/{version}/preview',headers=headers,json={'report_hash':item['report_hash']})
    assert preview.status_code==200,preview.text
    assert len(preview.json()['samples'])==20
    assert preview.json()['samples'][0]['response']['status']=='answered'
    assert preview.json()['samples'][0]['response']['citations'][0]['pages']==[1]
    assert preview.json()['samples'][-1]['response']['status']=='refused'

    confirmed=confirm(client,headers,version,item)
    assert confirmed.status_code==200,confirmed.text
    published=client.post(f'/api/admin/versions/{version}/publish',headers=headers,json={'report_hash':item['report_hash']})
    assert published.status_code==200,published.text

    backend=TestClient(create_app(llm=GroundedFixtureLM(),knowledge_provider=ActiveKnowledge(store)))
    assert backend.get('/api/health').json()['kb_ready'] is True
    answer=backend.post('/api/chat',json={'question':'evaluation yes 0'})
    assert answer.status_code==200 and answer.json()['status']=='answered'
    assert answer.json()['citations'][0]['id']==chunk and answer.json()['citations'][0]['pages']==[1]

    revoked=client.post(f'/api/admin/versions/{version}/revoke',headers=headers,json={'reason':'Synthetic fixture lifecycle complete.'})
    assert revoked.status_code==200,revoked.text
    assert backend.get('/api/health').json()['kb_ready'] is False
    after_revoke=backend.post('/api/chat',json={'question':'evaluation yes 0'}).json()
    assert after_revoke['status']=='refused' and after_revoke['citations']==[]


def test_failed_retrieval_cannot_be_confirmed(environment):
    async def failed(path,suite): return (await fake_qa(path,suite))|{'retrieval_passed':False}
    store,client,headers,version,suite,item=evaluated(environment,evaluator=failed)
    assert confirm(client,headers,version,item).status_code==409
    assert not ActiveKnowledge(store)()[0].validated


def test_old_report_and_index_failure_preserve_active_pointer(environment):
    async def failing_index(retriever): raise httpx.ConnectError('fixture index offline')
    store,client,headers,version,suite,item=evaluated(environment,indexer=failing_index)
    wrong={**item,'report_hash':'0'*64}
    seed_preview(store,version)
    assert confirm(client,headers,version,wrong).status_code==409
    assert confirm(client,headers,version,item).status_code==200
    assert client.post(f'/api/admin/versions/{version}/publish',headers=headers,json={'report_hash':item['report_hash']}).status_code==503
    assert not ActiveKnowledge(store)()[0].validated
    with store.connect() as db:
        assert db.execute('SELECT ma_phien_ban FROM kho_kien_thuc_dang_dung').fetchone()['ma_phien_ban'] is None


def test_failed_replacement_index_preserves_previous_active_release(environment):
    store,client,headers,old_version,suite=prepared(environment)
    assert client.post(f'/api/admin/versions/{old_version}/evaluate',headers=headers,json={'suite':suite}).status_code==200
    old_report=client.get('/api/admin/versions').json()['items'][0]
    seed_preview(store,old_version)
    assert confirm(client,headers,old_version,old_report).status_code==200
    assert client.post(f'/api/admin/versions/{old_version}/publish',headers=headers,json={'report_hash':old_report['report_hash']}).status_code==200
    old_kb,old_retriever=ActiveKnowledge(store)()
    assert old_kb.validated and old_retriever

    async def failing_index(retriever): raise httpx.ConnectError('replacement fixture index offline')
    _,replacement_client,replacement_headers,new_version,new_suite=prepared(environment,indexer=failing_index)
    evaluated_result=replacement_client.post(f'/api/admin/versions/{new_version}/evaluate',headers=replacement_headers,json={'suite':new_suite})
    assert evaluated_result.status_code==200,evaluated_result.text
    new_report=next(item for item in replacement_client.get('/api/admin/versions').json()['items'] if item['ma_phien_ban']==new_version)
    seed_preview(store,new_version)
    assert confirm(replacement_client,replacement_headers,new_version,new_report).status_code==200
    result=replacement_client.post(f'/api/admin/versions/{new_version}/publish',headers=replacement_headers,json={'report_hash':new_report['report_hash']})
    assert result.status_code==503
    active_kb,active_retriever=ActiveKnowledge(store)()
    assert active_kb.version==old_version and active_retriever.collection==old_retriever.collection


def test_real_qdrant_partial_candidate_is_deleted_after_index_failure(environment,monkeypatch):
    """Exercise rollback against a real disposable Qdrant collection."""
    from kb_lifecycle import publish
    from vector_store import QdrantKnowledge
    from uuid import uuid4
    store,client,headers,version,suite,item=evaluated(environment)
    seed_preview(store,version)
    assert confirm(client,headers,version,item).status_code==200
    created={}

    async def no_embedding_probe(retriever):
        return None

    async def partial_real_index(retriever):
        created['name']=retriever.collection
        await retriever.ensure_collection()
        async with httpx.AsyncClient(timeout=30,headers=retriever.headers) as qdrant:
            response=await qdrant.put(f'{retriever.url}/collections/{retriever.collection}/points?wait=true',json={
                'points':[{'id':str(uuid4()),'vector':[1.0]+[0.0]*(retriever.dim-1),
                           'payload':{'kb_version':version,'fixture':'partial-index'}}]})
            response.raise_for_status()
            assert response.json()['status']=='ok'
        raise httpx.ConnectError('intentional failure after partial Qdrant upsert')

    monkeypatch.setattr('kb_lifecycle.verify_embedding',no_embedding_probe)
    monkeypatch.setattr(QdrantKnowledge,'index',partial_real_index)
    with pytest.raises(httpx.ConnectError,match='intentional failure'):
        asyncio.run(publish(store,version,'fixture-admin',item['report_hash']))

    assert created['name'].startswith('kb_cong_bo_')
    retriever=QdrantKnowledge(__import__('app').Knowledge([],version,False,None,MODEL,1024))
    with httpx.Client(timeout=15,headers=retriever.headers) as qdrant:
        response=qdrant.get(f'{retriever.url}/collections/{created["name"]}')
        assert response.status_code==404
    with store.connect() as db:
        assert db.execute('SELECT ma_phien_ban,ten_collection FROM kho_kien_thuc_dang_dung').fetchone()=={'ma_phien_ban':None,'ten_collection':None}


def test_changed_candidate_and_unreviewed_suite_blocked(environment):
    store,client,headers,version,suite,item=evaluated(environment)
    suite['reviewed_by']='someone-else'
    assert client.post(f'/api/admin/versions/{version}/evaluate',headers=headers,json={'suite':suite}).status_code==409
    with store.connect() as db: db.execute("UPDATE doan_kien_thuc SET noi_dung='Changed synthetic content.'")
    assert confirm(client,headers,version,item).status_code==409


def test_revoke_during_index_prevents_activation(environment):
    holder={}
    async def concurrent_index(retriever): revoke(holder['store'],retriever.kb.version,'fixture','Concurrent fixture revocation.')
    store,client,headers,version,suite,item=evaluated(environment,indexer=concurrent_index);holder['store']=store
    seed_preview(store,version)
    assert confirm(client,headers,version,item).status_code==200
    assert client.post(f'/api/admin/versions/{version}/publish',headers=headers,json={'report_hash':item['report_hash']}).status_code==409
    assert not ActiveKnowledge(store)()[0].validated


def test_revoke_during_answer_discards_stale_citations(environment,monkeypatch):
    from vector_store import QdrantKnowledge
    store,client,headers,version,suite,item=evaluated(environment)
    seed_preview(store,version)
    assert confirm(client,headers,version,item).status_code==200
    assert client.post(f'/api/admin/versions/{version}/publish',headers=headers,json={'report_hash':item['report_hash']}).status_code==200
    async def retrieve(self,question): return self.kb.chunks
    monkeypatch.setattr(QdrantKnowledge,'retrieve',retrieve)
    class RevokingLM:
        model='engineering-fixture'
        async def answer(self,question,chunks):
            revoke(store,version,'fixture','Concurrent answer fixture revocation.')
            return [{'source_id':chunks[0].id,'quote':chunks[0].text}]
    backend=TestClient(create_app(llm=RevokingLM(),knowledge_provider=ActiveKnowledge(store)))
    response=backend.post('/api/chat',json={'question':'fixture question'}).json()
    assert response['status']=='refused' and response['citations']==[]


def test_database_outage_does_not_reuse_approved_snapshot():
    import psycopg
    class BrokenStore:
        def connect(self): raise psycopg.OperationalError('engineering fixture offline')
    assert not ActiveKnowledge(BrokenStore())()[0].validated


def test_candidate_preview_uses_api_quote_guard_and_stays_unpublished(environment,monkeypatch):
    from vector_store import QdrantKnowledge
    from kb_lifecycle import preview_answers
    store,client,headers,version,suite,item=evaluated(environment)
    async def retrieve(self,question): return self.kb.chunks if ' yes ' in question else []
    monkeypatch.setattr(QdrantKnowledge,'retrieve',retrieve)
    class FixtureLM:
        model='engineering-fixture'
        async def answer(self,question,chunks): return [{'source_id':chunks[0].id,'quote':chunks[0].text}]
    in_loop=[];connect=store.connect
    def guarded_connect():
        try:asyncio.get_running_loop();in_loop.append(True)
        except RuntimeError:in_loop.append(False)
        return connect()
    monkeypatch.setattr(store,'connect',guarded_connect)
    preview=asyncio.run(preview_answers(store,version,'fixture',item['report_hash'],indexer=fake_index,llm=FixtureLM()))
    assert in_loop and not any(in_loop)
    assert len(preview['samples'])==20
    assert preview['samples'][0]['response']['citations'][0]['pages']==[1]
    assert preview['samples'][-1]['response']['status']=='refused'
    assert not ActiveKnowledge(store)()[0].validated
    assert confirm(client,headers,version,item).status_code==200


def test_wrong_answer_or_false_accept_blocks_confirmation(environment):
    store,client,headers,version,suite,item=evaluated(environment)
    seed_preview(store,version)
    with store.connect() as db:
        row=db.execute('SELECT bao_cao_cau_tra_loi FROM kiem_dinh_kien_thuc').fetchone()
        preview=row['bao_cao_cau_tra_loi'];preview['samples'][-1]['response']={'status':'answered','citations':[{'id':'invented-source'}]}
        db.execute('UPDATE kiem_dinh_kien_thuc SET bao_cao_cau_tra_loi=%s',(Jsonb(preview),))
    assert confirm(client,headers,version,item).status_code==409


@pytest.mark.parametrize('revision',[REVISION,'wrong-revision'])
def test_preview_and_publish_embedding_contract(monkeypatch,revision):
    from kb_lifecycle import verify_embedding
    from types import SimpleNamespace
    real_client=httpx.AsyncClient
    handler=lambda request:httpx.Response(200,json={'model':MODEL,'revision':revision,'dimension':1024})
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kwargs:real_client(transport=httpx.MockTransport(handler),**kwargs))
    retriever=SimpleNamespace(embedding_url='http://embedding-fixture/v1')
    if revision==REVISION: asyncio.run(verify_embedding(retriever))
    else:
        with pytest.raises(ValueError): asyncio.run(verify_embedding(retriever))
