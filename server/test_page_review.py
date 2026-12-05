"""Page preparation uses isolated PostgreSQL schemas and non-medical fixtures."""
import json
from copy import deepcopy
from pathlib import Path
import hashlib
from test_admin import environment,login,upload,fixture_parser,review_data,ORIGIN,SOURCE
from admin_worker import process_one
from page_worker import process_page
from page_review import effective_report,overview
from kb_pipeline import digest
from kb_release import build_candidate

def missing_job(environment):
    store,client,runtime=environment;headers=login(client);identifier=upload(client,headers)
    def parse(pdf,output,mode,source):
        report,_=fixture_parser(pdf,output,mode,source)
        report['empty_pages_requiring_review']=[2];report['issues']=[];report['status']='needs_review'
        (output/'document.json').write_text(json.dumps(report),encoding='utf-8')
    assert process_one(store,runtime,parse)
    job=client.get('/api/admin/jobs/'+identifier).json()
    return store,client,runtime,headers,identifier,job

def context(job):return {'report_hash':job['ma_bam_ket_qua'],'preparation_hash':job['preparation_hash']}

def test_busy_parser_keeps_page_recovery_queued(environment):
    from ocr.parse_pdf import ParserBusyError
    store,client,runtime,headers,id,job=missing_job(environment)
    task=queue(client,headers,id,job,kind='trich_lai')
    def busy(*args):raise ParserBusyError('Engineering fixture: parser is occupied')
    assert process_page(store,runtime,parser=busy) is False
    with store.connect() as db:
        row=db.execute('SELECT trang_thai,thong_bao_loi FROM tac_vu_phuc_hoi_trang WHERE ma_tac_vu_trang=%s',(task,)).fetchone()
    assert row['trang_thai']=='cho_xu_ly' and row['thong_bao_loi'] is None

def test_exclude_restore_and_unresolved_gate(environment):
    store,client,runtime,headers,id,job=missing_job(environment)
    assert job['quality']['unresolved_pages']==[2]
    assert client.post('/api/admin/jobs/'+id+'/review',headers=headers,json=review_data(job)).status_code==409
    url='/api/admin/jobs/'+id+'/pages/decision';data={**context(job),'pages':[2],'action':'loai','reason':'Exclude engineering fixture page.'}
    assert client.post(url,json=data,headers={'Origin':ORIGIN}).status_code==403
    r=client.post(url,json=data,headers=headers);assert r.status_code==200,r.text
    current=r.json();assert current['quality']['unresolved_pages']==[] and current['quality']['excluded']==1
    assert store.job(id)['ket_qua']['empty_pages_requiring_review']==[2]
    assert client.post(url,json=data,headers=headers).status_code==409
    r=client.post(url,json={**context(current),'pages':[2],'action':'hoan_tac','reason':'Restore engineering page.'},headers=headers)
    assert r.status_code==200 and r.json()['quality']['unresolved_pages']==[2]
    assert client.post('/api/admin/jobs/'+id+'/review',headers=headers,json=review_data(job)).status_code==409

def restored(text,page,target=384):
    block={'id':0,'text':text,'label':'text','route':'manual','needs_review':True,'provenance':[{'page_no':page}]}
    c={'block_id':0,'text':text,'start':0,'end':len(text),'tokens':20,'label':'text','needs_review':True,'provenance':block['provenance']}
    return {'blocks':[block],'chunks':[c],'issues':[],'empty_pages_requiring_review':[],'method':'manual'}

def queue(client,headers,id,job,kind='nhap_tay'):
    r=client.post('/api/admin/jobs/'+id+'/pages/2/recover',headers=headers,json={**context(job),'kind':kind,'mode':'off','text':'Engineering fixture manual page content.','reason':'Recover fixture page only.'})
    assert r.status_code==202,r.text
    return r.json()['task']

def test_manual_preview_accept_export_provenance_and_lock(environment):
    store,client,runtime,headers,id,job=missing_job(environment);task=queue(client,headers,id,job)
    assert process_page(store,runtime,manual=restored)
    url='/api/admin/jobs/'+id+'/page-tasks/'+task
    preview=client.get(url).json();assert preview['status']=='san_sang'
    assert client.get('/api/admin/jobs/'+id).json()['quality']['unresolved_pages']==[2]
    accept={**context(job),'result_hash':preview['result_hash'],'checked':False}
    assert client.post(url+'/accept',headers=headers,json=accept).status_code==409
    r=client.post(url+'/accept',headers=headers,json={**accept,'checked':True});assert r.status_code==200,r.text
    prepared=r.json();assert prepared['quality']['unresolved_pages']==[] and prepared['quality']['recovered']==1
    index=prepared['original_chunk_count'];c=prepared['ket_qua']['chunks'][index]
    assert c['text_origin']=='manual' and c['provenance']==[{'page_no':2}]
    data={**review_data(prepared),**context(prepared),'purpose':'rag','correction_hash':prepared['correction_hash'],
          'choices':[{'index':index,'class_id':None,'section':'general'}]}
    response=client.post('/api/admin/jobs/'+id+'/review',headers=headers,json=data)
    assert response.status_code==200,response.text
    with store.connect() as db:
        body,manifest=build_candidate(db,response.json()['version']);exported=json.loads(body.splitlines()[0])
        assert exported['pages']==[2] and exported['provenance']['page_recovery']['origin']=='manual'
        assert exported['text']==c['text'] and manifest['qa_validated'] is False
        assert manifest['source_scope'][0]['page_decisions'][0]['page']==2
        assert manifest['source_scope'][0]['page_decisions'][0]['action']=='bo_sung'
    assert client.post('/api/admin/jobs/'+id+'/pages/decision',headers=headers,json={**context(prepared),'pages':[2],'action':'loai','reason':'Cannot alter locked candidate.'}).status_code==409

def test_single_page_reparse_and_failure_preserve_previous_decision(environment):
    store,client,runtime,headers,id,job=missing_job(environment)
    task=queue(client,headers,id,job,'trich_lai')
    def parser(pdf,output,mode,source):
        import pypdfium2 as pdfium
        with pdfium.PdfDocument(str(pdf)) as doc:assert len(doc)==1
        result=restored('Engineering recovered single page.',1)
        result.update(sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(),source=source,settings={'target':384})
        output.mkdir(parents=True);(output/'document.json').write_text(json.dumps(result))
    assert process_page(store,runtime,parser=parser)
    url='/api/admin/jobs/'+id+'/page-tasks/'+task;preview=client.get(url).json()
    assert preview['status']=='san_sang' and preview['result']['chunks'][0]['provenance']==[{'page_no':2}]
    r=client.post(url+'/accept',headers=headers,json={**context(job),'result_hash':preview['result_hash'],'checked':True});assert r.status_code==200,r.text
    prepared=r.json();old=prepared['preparation_hash'];task=queue(client,headers,id,prepared,'trich_lai')
    def fail(*args):raise RuntimeError('Simulated OCR failure')
    assert process_page(store,runtime,parser=fail)
    assert client.get('/api/admin/jobs/'+id+'/page-tasks/'+task).json()['status']=='loi'
    assert client.get('/api/admin/jobs/'+id).json()['preparation_hash']==old

def test_page_recovery_timeout_has_retryable_actionable_message(environment,monkeypatch):
    from admin_worker import ParserExecutionTimeout
    store,client,runtime,headers,id,job=missing_job(environment)
    task=queue(client,headers,id,job,'trich_lai')
    def timeout(*args):raise ParserExecutionTimeout('fixture parser timeout')
    monkeypatch.setattr('admin_worker.run_parser_isolated',timeout)
    assert process_page(store,runtime)
    response=client.get('/api/admin/jobs/'+id+'/page-tasks/'+task).json()
    assert response['status']=='loi'
    assert 'vượt giới hạn thời gian' in response['error']
    assert 'Checkpoint hợp lệ được giữ lại' in response['error']
    assert client.get('/api/admin/jobs/'+id).json()['preparation_hash']==job['preparation_hash']


def test_page_recovery_memory_limit_preserves_current_draft(environment,monkeypatch):
    from admin_worker import ParserMemoryLimit
    store,client,runtime,headers,id,job=missing_job(environment)
    task=queue(client,headers,id,job,'trich_lai')
    def memory_limit(*args):raise ParserMemoryLimit('synthetic low-memory trigger')
    monkeypatch.setattr('admin_worker.run_parser_isolated',memory_limit)
    assert process_page(store,runtime)
    response=client.get('/api/admin/jobs/'+id+'/page-tasks/'+task).json()
    assert response['status']=='loi'
    assert 'RAM khả dụng xuống dưới 768 MiB' in response['error']
    assert 'synthetic low-memory trigger' not in response['error']
    assert client.get('/api/admin/jobs/'+id).json()['preparation_hash']==job['preparation_hash']

def test_selection_survives_refresh_and_stale_save_rejected(environment):
    store,client,runtime,headers,id,job=missing_job(environment)
    data={**context(job),'selection_hash':job['selection_hash'],'policy':{'mode':'all','excluded':['raw:0']}}
    url='/api/admin/jobs/'+id+'/selection'
    r=client.put(url,json=data,headers=headers);assert r.status_code==200,r.text
    assert client.get('/api/admin/jobs/'+id).json()['selection']==data['policy']
    assert client.put(url,json=data,headers=headers).status_code==409

def test_cross_page_chunks_and_large_quality_summary():
    b={'id':0,'text':'Engineering multi-page fixture.','provenance':[{'page_no':1},{'page_no':2}],'needs_review':False}
    c={'block_id':0,'text':b['text'],'start':0,'end':len(b['text']),'tokens':12,'label':'text','provenance':b['provenance']}
    report={'pages':[{'page':n,'route':'hybrid'} for n in range(1,401)],'blocks':[b],'chunks':[c],'empty_pages_requiring_review':[2],'issues':[]}
    decision={'page':2,'action':'loai','reason':'Excluded fixture','payload':None,'actor':'fixture','updated_on':'2026-10-11'}
    assert effective_report(report,[decision])['chunks'][0]['excluded']
    q=overview(report,[decision]);assert q['total']==400 and q['ocr']==400 and q['unresolved_pages']==[]

def test_short_chunk_quality_is_triage_only_and_tracks_source_pages():
    report={
        'pages':[{'page':1,'route':'native'},{'page':2,'route':'hybrid'}],
        'blocks':[],
        'chunks':[
            {'text':'Tiêu đề','tokens':2,'provenance':[{'page_no':1}]},
            {'text':'  nhãn  ','tokens':1,'provenance':[{'page_no':2}]},
            {'text':'x'*21,'tokens':6,'provenance':[{'page_no':2}]},
            {'text':'','tokens':0,'provenance':[{'page_no':2}]},
        ],
        'empty_pages_requiring_review':[],'issues':[]
    }
    q=overview(report,[])
    assert q['short_chunks']==2
    assert q['short_chunk_pages']==[{'page':1,'count':1},{'page':2,'count':1}]
    assert q['eligible_chunks']==3
