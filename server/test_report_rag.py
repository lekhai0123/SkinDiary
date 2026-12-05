from fastapi.testclient import TestClient
from fastapi import FastAPI
import report_rag
from app import Knowledge,create_app
from test_app import CHUNK,FakeLM

def test_preview_requires_explicit_consent_and_keeps_production_unvalidated(monkeypatch):
    kb=Knowledge([CHUNK],'report-fixture',False,.55)
    class Retriever:
        activation='fixture'
        async def retrieve(self,q):return [CHUNK]
    monkeypatch.setattr(report_rag,'report_snapshot',lambda:(kb,Retriever()))
    api=create_app(knowledge=kb,llm=FakeLM())
    report_rag.install_report_routes(api,llm=FakeLM())
    client=TestClient(api)
    denied=client.post('/api/report/chat',json={'question':'fixture'})
    assert denied.status_code==403 and denied.json()['error']['code']=='forbidden'
    assert client.post('/api/chat',json={'question':'fixture'}).json()['status']=='refused'
    assert not client.get('/api/health').json()['kb_ready']
    r=client.post('/api/report/chat',json={'question':'fixture','preview_consent':True})
    assert r.status_code==200
    assert r.headers['x-api-version']=='1.0.0'
    result=r.json();assert result['status']=='answered' and result['preview'] and not result['qa_validated']
    assert result['citations'][0]['id']==CHUNK.id
    assert client.post('/api/report/chat',json={'question':'fixture','preview_consent':True,'image':'no'}).status_code==422

def test_report_not_ready_or_revoked_fails_closed(monkeypatch):
    def unavailable():raise ValueError('Not ready')
    monkeypatch.setattr(report_rag,'report_snapshot',unavailable)
    api=FastAPI();report_rag.install_report_routes(api)
    assert TestClient(api).post('/api/report/chat',json={'question':'fixture','preview_consent':True}).status_code==503

def test_unsupported_report_generation_mode_is_not_ready_and_fails_closed(monkeypatch,tmp_path):
    config=tmp_path/'report-config.json'
    config.write_text('{"version":"fixture","ready":true,"generation":"unknown"}',encoding='utf-8')
    monkeypatch.setattr(report_rag,'CONFIG',config)
    api=FastAPI();report_rag.install_report_routes(api)
    client=TestClient(api)
    status=client.get('/api/report/status')
    assert status.status_code==200
    assert status.json()['ready'] is False and status.json()['generation'] is None
    assert client.post('/api/report/chat',json={'question':'fixture','preview_consent':True}).status_code==503

def test_initial_snapshot_reused_but_final_activation_rechecked(monkeypatch):
    calls=[]
    class Retriever:
        activation='fixture'
        async def retrieve(self,q):return [CHUNK]
    def snapshot():
        try:__import__('asyncio').get_running_loop();calls.append(True)
        except RuntimeError:calls.append(False)
        return Knowledge([CHUNK],'before' if len(calls)==1 else 'after',False,.55),Retriever()
    monkeypatch.setattr(report_rag,'report_snapshot',snapshot)
    api=FastAPI();report_rag.install_report_routes(api,llm=FakeLM())
    result=TestClient(api).post('/api/report/chat',json={'question':'fixture','preview_consent':True}).json()
    assert calls==[False,False] and result['status']=='refused' and result['citations']==[]
