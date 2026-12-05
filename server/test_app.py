"""Engineering fixtures only; these are not medical knowledge or clinical validation."""
import asyncio
import httpx
import pytest
import threading
import time
from fastapi.testclient import TestClient
from app import Chunk, Knowledge, LMStudio, create_app, verified_quotes

TEXT = 'Nhật ký thử nghiệm dùng mã màu xanh. Mỗi bản ghi thử nghiệm có một ngày tạo.'
CHUNK = Chunk(id='fixture-1', class_id='fixture', title='Nhật ký thử nghiệm', text=TEXT,
              section='overview', source_url='https://example.org/fixture', verified=True,
              reviewed_by='automated-engineering-fixture', reviewed_on='2026-10-06')

class FakeLM:
    model = 'test-double'
    calls = 0
    def __init__(self, items=None, fail=False):
        self.items = items; self.fail = fail
    async def answer(self, question, chunks):
        self.calls += 1
        if self.fail:
            raise httpx.ConnectError('fixture offline')
        return self.items if self.items is not None else [{'source_id':CHUNK.id, 'quote':TEXT}]

def client(validated=True, llm=None):
    return TestClient(create_app(Knowledge([CHUNK], 'fixture-only', validated, .01), llm or FakeLM()))

def test_unvalidated_kb_refuses_without_calling_llm():
    lm=FakeLM(); api=client(False, lm)
    assert api.get('/api/health').json()['kb_ready'] is False
    assert api.get('/api/kb/version').json()['ready'] is False
    assert api.get('/api/disease/fixture').status_code == 404
    assert api.get('/api/diseases').json()['items']==[]
    assert api.post('/api/chat',json={'question':'nhật ký'}).json()['status'] == 'refused'
    assert lm.calls == 0

def test_verified_answer_has_traceable_quote():
    http_response=client().post('/api/chat',json={'question':'nhật ký thử nghiệm'})
    assert http_response.headers['x-api-version']=='1.0.0'
    response=http_response.json()
    assert response['status']=='answered'
    assert response['answer']==TEXT+' [1]'
    assert response['citations'][0]['quote']==TEXT
    assert response['citations'][0]['id']==CHUNK.id
    assert response['footer']

def test_api_version_header_covers_mounted_router_error_responses():
    api=TestClient(create_app(Knowledge([CHUNK],'fixture-only',True,.01),FakeLM(),journal=object()))
    response=api.get('/api/journal')
    assert response.status_code==401
    assert response.headers['x-api-version']=='1.0.0'
    assert response.json()['error']=={'code':'unauthorized','message':'Thiếu khóa truy cập thiết bị.'}

def test_journal_unconfigured_database_returns_stable_service_error():
    api=TestClient(create_app(Knowledge([], 'fixture-only',False,None),FakeLM(),journal=None))
    response=api.get('/api/journal',headers={'Authorization':'Bearer '+'A'*40})
    assert response.status_code==503
    assert response.json()['error']['code']=='service_unavailable'

def test_unexpected_api_exception_returns_generic_non_sensitive_error():
    api=create_app(Knowledge([CHUNK],'fixture-only',True,.01),FakeLM())
    @api.get('/api/fixture-failure')
    def fixture_failure():raise RuntimeError('SYNTHETIC_PRIVATE_MARKER')
    response=TestClient(api,raise_server_exceptions=False).get('/api/fixture-failure')
    assert response.status_code==500
    assert response.headers['x-api-version']=='1.0.0'
    assert response.json()=={'detail':'Tạm thời không thể xử lý yêu cầu.',
        'error':{'code':'internal_error','message':'Tạm thời không thể xử lý yêu cầu.'}}
    assert 'SYNTHETIC_PRIVATE_MARKER' not in response.text

def test_local_bm25_retrieval_prefers_specific_evidence_chunk():
    target=CHUNK.model_copy(update={'id':'target','title':'SCC','text':'SCC can develop from a specific precursor lesion.'})
    distractor=CHUNK.model_copy(update={'id':'distractor','title':'General skin care','text':'General skin care does not discuss this tumor.'})
    kb=Knowledge([distractor,target],'fixture-only',True,.01)
    assert [chunk.id for chunk in kb.retrieve('SCC precursor lesion')]==['target']
    assert [chunk.id for chunk in kb.retrieve('SCC precursor lesion',limit=1)]==['target']
    with pytest.raises(ValueError): kb.retrieve('SCC',limit=0)

def test_bm25_fallback_runs_off_event_loop(monkeypatch):
    kb=Knowledge([CHUNK],'fixture-only',True,.01)
    threads=[]
    def retrieve(question):
        threads.append(threading.get_ident())
        return [CHUNK]
    class ThreadAwareLM(FakeLM):
        async def answer(self,question,chunks):
            self.answer_thread=threading.get_ident()
            return [{'source_id':CHUNK.id,'quote':TEXT}]
    monkeypatch.setattr(kb,'retrieve',retrieve)
    model=ThreadAwareLM()
    response=TestClient(create_app(kb,model)).post('/api/chat',json={'question':'nhật ký thử nghiệm'})
    assert response.status_code==200 and response.json()['status']=='answered'
    assert len(threads)==1 and threads[0]!=model.answer_thread

def test_bm25_fallback_timeout_is_retryable(monkeypatch):
    import app as app_module
    kb=Knowledge([CHUNK],'fixture-only',True,.01)
    def slow_retrieve(question):
        time.sleep(.05)
        return [CHUNK]
    monkeypatch.setattr(kb,'retrieve',slow_retrieve)
    monkeypatch.setattr(app_module,'RETRIEVAL_TIMEOUT_SECONDS',.001)
    response=TestClient(create_app(kb,FakeLM())).post('/api/chat',json={'question':'nhật ký thử nghiệm'}).json()
    assert response['status']=='unavailable' and response['citations']==[]

def test_bm25_fallback_handles_concurrent_chat_requests():
    kb=Knowledge([CHUNK],'fixture-only',True,.01)
    barrier=threading.Barrier(2)
    def retrieve(question):
        barrier.wait(timeout=2)
        return [CHUNK]
    kb.retrieve=retrieve
    api=create_app(kb,FakeLM())
    async def send_both():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api),base_url='http://test') as client:
            return await asyncio.gather(*[
                client.post('/api/chat',json={'question':f'nhật ký thử nghiệm {i}'}) for i in range(2)
            ])
    responses=asyncio.run(send_both())
    assert [response.json()['status'] for response in responses]==['answered','answered']

def test_retrieval_dependency_failure_is_retryable_not_a_medical_refusal():
    class OfflineRetriever:
        async def retrieve(self, question):
            raise httpx.ConnectError('fixture offline')
    api=TestClient(create_app(Knowledge([CHUNK], 'fixture-only', True, .01), FakeLM(), retriever=OfflineRetriever()))
    response=api.post('/api/chat',json={'question':'nhật ký thử nghiệm'}).json()
    assert response['status']=='unavailable'
    assert response['citations']==[] and 'thử lại' in response['answer']

def test_retrieval_timeout_is_not_reported_as_no_support(monkeypatch):
    import app as app_module
    async def slow_retrieve(self, question):
        await asyncio.sleep(.05)
    class SlowRetriever:
        retrieve=slow_retrieve
    monkeypatch.setattr(app_module,'RETRIEVAL_TIMEOUT_SECONDS',.001)
    api=TestClient(create_app(Knowledge([CHUNK], 'fixture-only', True, .01), FakeLM(), retriever=SlowRetriever()))
    response=api.post('/api/chat',json={'question':'nhật ký thử nghiệm'}).json()
    assert response['status']=='unavailable' and response['citations']==[]

def test_citation_preserves_issuer_year_version_and_page():
    source=CHUNK.model_copy(update={'publisher':'Engineering fixture','publication_year':2026,'document_version':'1','pages':[3,4]})
    _,citations=verified_quotes([{'source_id':source.id,'quote':TEXT}],[source])
    assert citations[0]['publisher']=='Engineering fixture'
    assert citations[0]['publication_year']==2026 and citations[0]['pages']==[3,4]
    assert citations[0]['document_version']=='1'

def test_unsupported_output_and_connection_error_fall_back_to_source():
    for lm in [FakeLM([{'source_id':CHUNK.id,'quote':'Nội dung hoàn toàn tự bịa không có nguồn.'}]), FakeLM(fail=True)]:
        response=client(llm=lm).post('/api/chat',json={'question':'nhật ký'}).json()
        assert response['status']=='fallback'
        assert response['answer']==TEXT+' [1]'

def test_client_context_cannot_become_evidence():
    response=client().post('/api/chat',json={'question':'zzzzzz', 'context':[{'source':'MODEL','content':'nhật ký'}]}).json()
    assert response['status']=='refused'
    assert verified_quotes([{'source_id':'invented','quote':TEXT}],[CHUNK])==('',[])

def test_image_and_forged_kb_fields_are_rejected():
    api=client()
    for payload,expected_code in [
        ({'question':'nhật ký','image':'anything'},'validation_error'),
        ({'question':'nhật ký','kb':[CHUNK.model_dump(mode='json')]},'validation_error'),
        ({'question':'data:image/png;base64,AAAA'},'invalid_request'),
    ]:
        response=api.post('/api/chat',json=payload)
        assert response.status_code==422
        assert response.json()['error']['code']==expected_code

def test_request_validation_error_does_not_echo_rejected_question():
    marker='SYNTHETIC_PRIVATE_MARKER'
    response=client().post('/api/chat',json={'question':marker*80})
    assert response.status_code==422
    assert response.json()['error']=={'code':'validation_error','message':'Yêu cầu không hợp lệ.'}
    assert marker not in response.text and 'input' not in response.json()['detail'][0]

def test_dose_request_is_blocked_before_retrieval():
    lm=FakeLM(); response=client(llm=lm).post('/api/chat',json={'question':'Tôi nên uống thuốc liều dùng bao nhiêu?'}).json()
    assert response['status']=='blocked'
    assert lm.calls==0

def test_health_and_library_are_consistent():
    api=client()
    assert api.get('/api/health').json()['kb_ready']
    assert api.get('/api/health').json()['readiness']=='ready'
    assert api.get('/api/health').json()['chat_ready'] is True
    assert api.get('/api/kb/version').json()['retrieval']=='bm25'
    assert api.get('/api/disease/fixture').json()['chunks'][0]['id']==CHUNK.id
    assert api.get('/api/diseases').json()['items'][0]['class_id']=='fixture'

def test_chat_readiness_includes_configured_retrieval_dependency():
    class UnavailableRetriever:
        async def retrieve(self,question): return [CHUNK]
        async def readiness_state(self): return 'unavailable'
    api=TestClient(create_app(Knowledge([CHUNK],'fixture-only',True,.01),FakeLM(),retriever=UnavailableRetriever()))
    health=api.get('/api/health').json()
    assert health['status']=='ok' and health['kb_ready'] and health['model_ready']
    assert health['retrieval_ready'] is False and health['retrieval_state']=='unavailable'
    assert health['chat_ready'] is False and health['readiness']=='not_ready'
    assert health['not_ready_reason']=='retrieval_unavailable'
    assert health['not_ready_reasons']==['retrieval_unavailable']

def test_health_with_unloaded_language_model_is_not_chat_ready():
    class UnloadedLM(FakeLM):
        async def loaded_state(self):return 'not_loaded'
    response=client(llm=UnloadedLM()).get('/api/health').json()
    assert response['kb_ready'] is True
    assert response['model_ready'] is False and response['model_state']=='not_loaded'
    assert response['chat_ready'] is False and response['readiness']=='not_ready'
    assert response['not_ready_reason']=='model_not_loaded'
    assert response['not_ready_reasons']==['model_not_loaded']

def test_health_lists_all_readiness_blockers_while_preserving_primary_reason():
    class UnavailableLM(FakeLM):
        async def loaded_state(self):return 'unavailable'
    api=TestClient(create_app(Knowledge([], 'unpublished',False,None),UnavailableLM()))
    health=api.get('/api/health').json()
    assert health['not_ready_reason']=='knowledge_base_unpublished'
    assert health['not_ready_reasons']==['knowledge_base_unpublished','model_unavailable']

def test_lmstudio_health_reads_native_model_catalog_without_sending_inference(monkeypatch):
    import app as app_module
    real_client=httpx.AsyncClient
    requests=[]
    def handler(request):
        requests.append((request.method,str(request.url),request.content))
        return httpx.Response(200,json={'models':[{
            'key':'gemma-4-e2b-it','loaded_instances':[{'id':'gemma-4-e2b-it'}],
        }]})
    def client_factory(**kwargs):
        return real_client(transport=httpx.MockTransport(handler),**kwargs)
    monkeypatch.setattr(app_module.httpx,'AsyncClient',client_factory)
    model=LMStudio()
    assert asyncio.run(model.loaded_state())=='loaded'
    assert requests==[('GET','http://127.0.0.1:1234/api/v1/models',b'')]

def test_lmstudio_auth_rejection_is_reported_without_exposing_response_body(monkeypatch):
    import app as app_module
    real_client=httpx.AsyncClient
    def handler(request):
        return httpx.Response(401,json={'error':'secret-rejected-token-marker'})
    monkeypatch.setattr(app_module.httpx,'AsyncClient',lambda **kwargs: real_client(
        transport=httpx.MockTransport(handler),**kwargs))
    model=LMStudio(api_token='synthetic-invalid-token')
    assert asyncio.run(model.loaded_state())=='auth_error'
    health=TestClient(create_app(Knowledge([], 'unpublished',False,None),model)).get('/api/health')
    assert health.status_code==200
    assert health.json()['model_state']=='auth_error'
    assert 'model_auth_error' in health.json()['not_ready_reasons']
    assert 'secret-rejected-token-marker' not in health.text

def test_lmstudio_health_uses_optional_bearer_token_without_logging_it(monkeypatch):
    import app as app_module
    real_client=httpx.AsyncClient
    seen=[]
    monkeypatch.setenv('LM_STUDIO_API_TOKEN','  test-only-token  ')
    def handler(request):
        seen.append(request.headers.get('authorization'))
        return httpx.Response(200,json={'models':[{'key':'gemma-4-e2b-it','loaded_instances':[{'id':'loaded'}]}]})
    monkeypatch.setattr(app_module.httpx,'AsyncClient',lambda **kwargs:real_client(transport=httpx.MockTransport(handler),**kwargs))
    assert asyncio.run(LMStudio().loaded_state())=='loaded'
    assert seen==['Bearer test-only-token']

def test_lmstudio_health_distinguishes_unloaded_and_unreachable(monkeypatch):
    import app as app_module
    real_client=httpx.AsyncClient
    responses=[
        httpx.Response(200,json={'models':[{'key':'gemma-4-e2b-it','loaded_instances':[]}]}),
        httpx.Response(401),
        httpx.Response(503),
        httpx.Response(200,json={'unexpected':[]}),
        httpx.Response(200,json=[]),
    ]
    for expected,response in zip(['not_loaded','auth_error','unavailable','unavailable','unavailable'],responses):
        def handler(request,response=response):return response
        monkeypatch.setattr(app_module.httpx,'AsyncClient',lambda **kwargs:real_client(
            transport=httpx.MockTransport(handler),**kwargs))
        assert asyncio.run(LMStudio().loaded_state())==expected

def test_live_smokes_refuse_before_inference_when_model_is_not_loaded():
    from smoke_preflight import require_loaded_model
    class Unloaded:
        calls=0
        async def loaded_state(self):return 'not_loaded'
        async def answer(self,*args):self.calls+=1;raise AssertionError('Must not infer')
    model=Unloaded()
    with pytest.raises(RuntimeError,match='no smoke inference was sent'):
        asyncio.run(require_loaded_model(model))
    assert model.calls==0

def test_live_smokes_distinguish_unavailable_model_catalog_before_inference():
    from smoke_preflight import require_loaded_model
    class Unavailable:
        calls=0
        async def loaded_state(self):return 'unavailable'
        async def answer(self,*args):self.calls+=1;raise AssertionError('Must not infer')
    model=Unavailable()
    with pytest.raises(RuntimeError,match='catalog is unavailable or unauthorized'):
        asyncio.run(require_loaded_model(model))
    assert model.calls==0

def test_chat_openapi_publishes_android_reply_and_citation_contract():
    api=create_app(Knowledge([CHUNK], 'fixture-only', True, .01),FakeLM())
    document=api.openapi();schema=document['components']['schemas']
    reply=schema['ChatReply'];citation=schema['ChatCitation']
    health=schema['HealthReply']
    assert document['info']['version']=='1.0.0'
    assert reply['properties']['status']['enum']==['answered','fallback','blocked','refused','unavailable']
    assert set(reply['required'])=={'status','answer','citations','footer','kb_version'}
    assert set(citation['required'])=={'id','title','url','quote','reference'}
    assert set(health['required'])=={'status','readiness','kb_ready','chat_ready','model_ready','model_state',
        'retrieval_ready','retrieval_state','not_ready_reason','not_ready_reasons','kb_chunks','model'}
    assert '/api/chat' in document['paths']
    assert document['paths']['/api/health']['get']['responses']['200']['content']['application/json']['schema']['$ref'].endswith('/HealthReply')
    assert document['paths']['/api/chat']['post']['responses']['422']['content']['application/json']['schema']['$ref'].endswith('/ApiErrorReply')

def test_all_android_api_routes_publish_strict_response_models():
    import report_rag
    api=create_app(Knowledge([CHUNK],'fixture-only',True,.01),FakeLM(),journal=object())
    report_rag.install_report_routes(api,llm=FakeLM())
    document=api.openapi()
    def response_schema(path,method):
        return document['paths'][path][method]['responses']['200']['content']['application/json']['schema']['$ref'].rsplit('/',1)[-1]
    def error_schema(path,method,status):
        return document['paths'][path][method]['responses'][str(status)]['content']['application/json']['schema']['$ref'].rsplit('/',1)[-1]
    expected={
        ('/api/kb/version','get'):'KBVersionReply',
        ('/api/diseases','get'):'DiseaseListReply',
        ('/api/disease/{class_id}','get'):'DiseaseDetailReply',
        ('/api/journal','get'):'JournalListReply',
        ('/api/journal','post'):'JournalSavedReply',
        ('/api/journal/delete','post'):'JournalDeletedReply',
        ('/api/journal','delete'):'JournalDeletedReply',
        ('/api/report/status','get'):'ReportStatusReply',
        ('/api/report/chat','post'):'ReportReply',
    }
    assert {key:response_schema(*key) for key in expected}==expected
    error_expectations={
        ('/api/disease/{class_id}','get',404),
        ('/api/journal','get',401),('/api/journal','get',503),
        ('/api/journal','post',401),('/api/journal','post',409),('/api/journal','post',422),('/api/journal','post',503),
        ('/api/journal/delete','post',401),('/api/journal/delete','post',422),('/api/journal/delete','post',503),
        ('/api/journal','delete',401),('/api/journal','delete',503),
        ('/api/report/chat','post',403),('/api/report/chat','post',422),('/api/report/chat','post',503),
        ('/api/health','get',500),('/api/kb/version','get',500),('/api/diseases','get',500),
        ('/api/disease/{class_id}','get',500),('/api/chat','post',500),
        ('/api/journal','get',500),('/api/report/status','get',500),('/api/report/chat','post',500),
    }
    assert all(error_schema(path,method,status)=='ApiErrorReply' for path,method,status in error_expectations)

def test_chat_rejects_oversized_json_before_parsing():
    api=TestClient(create_app(Knowledge([CHUNK], 'fixture-only', True, .01),FakeLM()))
    request=api.build_request('POST','/api/chat',content=b'{}',headers={
        'Content-Type':'application/json','Content-Length':str(64*1024+1)})
    response=api.send(request)
    assert response.status_code==413
    assert 'vượt giới hạn' in response.json()['detail']
    assert response.json()['error']['code']=='payload_too_large'

def test_unpublished_health_explains_not_ready_state():
    api=TestClient(create_app(Knowledge([], 'unpublished',False,None),FakeLM()))
    health=api.get('/api/health').json()
    version=api.get('/api/kb/version').json()
    assert health['status']=='ok'  # Liveness is distinct from product readiness.
    assert health['readiness']=='not_ready'
    assert health['chat_ready'] is False
    assert health['not_ready_reason']=='knowledge_base_unpublished'
    assert health['not_ready_reasons']==['knowledge_base_unpublished']
    assert version['ready'] is False and version['retrieval']=='unavailable'

def test_unreviewed_empty_manifest_does_not_claim_bm25_retrieval():
    kb=Knowledge([], 'unreviewed-empty-2026-10-06', False, None, 'BAAI/bge-m3', 1024)
    api=TestClient(create_app(kb,FakeLM()))
    version=api.get('/api/kb/version').json()
    assert version=={'version':'unreviewed-empty-2026-10-06','ready':False,
        'retrieval':'unavailable','embedding_model':None}

def test_health_liveness_survives_database_snapshot_failure():
    def unavailable_snapshot(): raise RuntimeError('database offline fixture')
    api=TestClient(create_app(llm=FakeLM(),knowledge_provider=unavailable_snapshot))
    response=api.get('/api/health')
    assert response.status_code==200
    assert response.json()=={'status':'ok','readiness':'not_ready','kb_ready':False,
        'chat_ready':False,'model_ready':True,'model_state':'assumed',
        'retrieval_ready':False,'retrieval_state':'unavailable',
        'not_ready_reason':'knowledge_state_unavailable','not_ready_reasons':['knowledge_state_unavailable'],
        'kb_chunks':0,'model':'test-double'}

def test_chat_reads_database_snapshot_outside_async_event_loop():
    checked=[]
    def provider():
        try: asyncio.get_running_loop(); checked.append(True)
        except RuntimeError: checked.append(False)
        return Knowledge([CHUNK],'fixture-only',True,.01),None
    response=TestClient(create_app(llm=FakeLM(),knowledge_provider=provider)).post('/api/chat',json={'question':'nhật ký thử nghiệm'})
    assert response.status_code==200 and response.json()['status']=='answered'
    assert checked==[False,False]

def test_general_rag_chunks_do_not_create_disease_library_cards():
    from fastapi.testclient import TestClient
    general=CHUNK.model_copy(update={'class_id':None,'section':'general'})
    kb=Knowledge([general],'general-rag-fixture',True,.1)
    client=TestClient(create_app(kb))
    assert client.get('/api/diseases').json()['items']==[]
    assert client.get('/api/disease/None').status_code==404

