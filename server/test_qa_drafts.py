"""Question suggestions persist as unreviewed drafts in isolated PostgreSQL."""
import asyncio,json
from psycopg.types.json import Jsonb
from fastapi.testclient import TestClient
from admin_app import create_admin
from admin_worker import process_one
from test_admin import environment,login,upload,fixture_parser,review_data
from test_kb_lifecycle import fake_qa
from qa_drafts import start,generate,read,save

def test_model_response_has_exact_source_keys(monkeypatch):
    import qa_drafts
    sources=[{'id':'long-original-source-'+str(i),'text':'Engineering text '+str(i)} for i in range(10)]
    class Client:
        def __init__(self,**kwargs):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def post(self,url,json):
            assert url.endswith('/api/v1/chat') and json['reasoning']=='off' and json['store'] is False
            result={'positive':{'S'+str(i+1).zfill(2):'Source question S'+str(i+1).zfill(2) for i in range(10)},
                    'negative':{'N'+str(i+1).zfill(2):'Absent question N'+str(i+1).zfill(2) for i in range(10)}}
            class Response:
                def raise_for_status(self):pass
                def json(self):return {'output':[{'type':'message','content':__import__('json').dumps(result)}]}
            return Response()
    monkeypatch.setattr(qa_drafts.httpx,'AsyncClient',Client)
    result=asyncio.run(qa_drafts.suggest(sources,'calibration'))
    assert [p['id'] for p in result['positive']]==[s['id'] for s in sources]
    assert len(qa_drafts.checked_suggestions(result,sources))==20

def test_suggestions_use_native_lm_studio_without_storage(monkeypatch):
    import qa_drafts
    sources=[{'id':f'source-{i}','text':f'Nội dung nguồn đã kiểm duyệt số {i} nói về đặc điểm được theo dõi trong tài liệu.'} for i in range(10)]
    positive={f'S{i+1:02d}':f'Câu hỏi nguồn số {i+1} là gì?' for i in range(10)}
    negative={f'N{i+1:02d}':f'Câu hỏi ngoài phạm vi số {i+1} là gì?' for i in range(10)}
    class Client:
        def __init__(self,**kwargs):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def post(self,url,json):
            assert url=='http://lmstudio.test/api/v1/chat'
            assert json['reasoning']=='off' and json['store'] is False
            assert json['max_output_tokens']==2200
            class Response:
                def raise_for_status(self):pass
                def json(self):return {'output':[{'type':'message','content':__import__('json').dumps({'positive':positive,'negative':negative},ensure_ascii=False)}]}
            return Response()
    monkeypatch.setenv('LM_STUDIO_URL','http://lmstudio.test/v1')
    monkeypatch.setenv('LM_STUDIO_API_TOKEN','fixture-draft-token')
    class TokenClient(Client):
        def __init__(self,**kwargs):assert kwargs['headers']=={'Authorization':'Bearer fixture-draft-token'}
    monkeypatch.setattr(qa_drafts.httpx,'AsyncClient',TokenClient)
    result=asyncio.run(qa_drafts.suggest(sources,'calibration'))
    assert len(result['positive'])==10 and len(result['negative'])==10
    assert result['positive'][0]['id']=='source-0'

def prepared(env):
    store,_,runtime=env
    async def generator(sources,split):return {'positive':[{'id':s['id'],'question':split+' source question '+str(i)} for i,s in enumerate(sources)],'negative':[split+' absent question '+str(i) for i in range(10)]}
    client=TestClient(create_admin(store,runtime,question_generator=generator,qa_evaluator=fake_qa));headers=login(client);jobid=upload(client,headers)
    def parse(pdf,output,mode,source):
        report,_=fixture_parser(pdf,output,mode,source)
        report['pages']=[{'page':i+1,'route':'native'} for i in range(20)]
        report['blocks']=[{'id':i,'text':('Engineering fixture content for topic '+str(i)+' ')*15,'label':'text','provenance':[{'page_no':i+1}]} for i in range(20)]
        report['chunks']=[{'block_id':i,'text':b['text'],'start':0,'end':len(b['text']),'tokens':100,'label':'text','provenance':b['provenance']} for i,b in enumerate(report['blocks'])]
        report['issues']=[];report['empty_pages_requiring_review']=[]
        (output/'document.json').write_text(json.dumps(report),encoding='utf-8')
    assert process_one(store,runtime,parse)
    job=client.get('/api/admin/jobs/'+jobid).json();data={**review_data(job),'purpose':'rag','choices':[{'index':i,'class_id':None,'section':'general'} for i in range(20)]}
    r=client.post('/api/admin/jobs/'+jobid+'/review',headers=headers,json=data);assert r.status_code==200
    return store,client,headers,r.json()['version']

def test_generate_edit_sources_and_explicit_evaluation_confirmation(environment,monkeypatch):
    store,client,headers,version=prepared(environment);url='/api/admin/versions/'+version
    assert client.get(url+'/questions').json()['draft'] is None
    assert client.post(url+'/questions/generate',json={}).status_code==403
    in_loop=[];connect=store.connect
    def guarded_connect():
        try:asyncio.get_running_loop();in_loop.append(True)
        except RuntimeError:in_loop.append(False)
        return connect()
    monkeypatch.setattr(store,'connect',guarded_connect)
    r=client.post(url+'/questions/generate',headers=headers,json={});assert r.status_code==202
    assert in_loop and not any(in_loop)
    draft=client.get(url+'/questions').json()['draft'];assert draft['status']=='san_sang'
    assert len(draft['content']['calibration'])==len(draft['content']['evaluation'])==20
    with store.connect() as db:
        assert db.execute('SELECT count(*) AS n FROM kiem_dinh_kien_thuc').fetchone()['n']==0
        assert not db.execute('SELECT ma_phien_ban FROM kho_kien_thuc_dang_dung').fetchone()['ma_phien_ban']
    content=draft['content'];content['calibration'][0]['question']='Edited engineering source question'
    r=client.put(url+'/questions',headers=headers,json={'expected_hash':draft['hash'],'content':content});assert r.status_code==200
    saved=r.json()['draft'];assert saved['hash']!=draft['hash']
    assert client.put(url+'/questions',headers=headers,json={'expected_hash':draft['hash'],'content':content}).status_code==409
    ids=content['calibration'][0]['expected_ids'];sources=client.get(url+'/question-sources',params={'ids':','.join(ids)}).json();assert sources['items'][0]['id']==ids[0]
    assert client.get(url+'/question-sources',params={'page':2}).json()['page']==2
    data={'suite':{'schema_version':1,'reviewed_by':'fixture',**content},'draft_hash':saved['hash']}
    assert client.post(url+'/evaluate',headers=headers,json=data).status_code==409
    assert client.post(url+'/evaluate',headers=headers,json={**data,'source_checked':True}).status_code==200

def test_generation_failure_keeps_previous_draft_and_rejects_forged_ids(environment):
    store,client,headers,version=prepared(environment);url='/api/admin/versions/'+version
    client.post(url+'/questions/generate',headers=headers,json={});old=read(store,version)
    src,kb_hash=start(store,version,'fixture',old['hash'])
    async def fail(*args):raise ValueError('Simulated model failure')
    asyncio.run(generate(store,version,'fixture',src,kb_hash,generator=fail))
    current=read(store,version);assert current['status']=='loi' and current['content']==old['content']
    content=current['content'];content['calibration'][0]['expected_ids']=['forged-source']
    assert client.put(url+'/questions',headers=headers,json={'expected_hash':current['hash'],'content':content}).status_code==409
