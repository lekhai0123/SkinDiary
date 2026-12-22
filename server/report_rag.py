"""Explicit local presentation of an unpublished candidate; never marks QA passed."""
import asyncio,json,os,time
from pathlib import Path
from typing import Literal
from uuid import NAMESPACE_URL,uuid5
import httpx
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field
from api_errors import api_error_responses
from kb_pipeline import MODEL,digest
from vector_store import QdrantKnowledge

ROOT=Path(__file__).resolve().parent
CONFIG=ROOT/'infra/runtime/report-rag.json'

class ReportRetriever(QdrantKnowledge):
    async def retrieve(self,question):
        from section_retrieval import expand_sections
        return expand_sections(await self.rank(question),self.kb.chunks,self.kb.threshold,question)

class ReportStatusReply(BaseModel):
    model_config=ConfigDict(extra='forbid')
    available:bool
    ready:bool
    reviewed:bool
    version:str | None = None
    indexed:int | None = None
    total:int | None = None
    generation:Literal['grounded','extractive'] | None = None
    chunking:str | None = None

def generation_mode(config):
    mode=config.get('generation','extractive')
    if mode not in ('grounded','extractive'):
        raise ValueError('Unsupported report generation mode.')
    return mode

def report_snapshot():
    from kb_release import build_candidate
    from admin_store import AdminStore
    from app import Knowledge,Chunk
    if not CONFIG.exists():raise ValueError('Chưa cấu hình tài liệu báo cáo.')
    config=json.loads(CONFIG.read_text(encoding='utf-8'))
    generation_mode(config)
    if not config.get('ready'):raise ValueError('Đang lập chỉ mục tài liệu báo cáo.')
    with AdminStore(os.environ['DATABASE_URL']).connect() as db:body,manifest=build_candidate(db,config['version'])
    from demo_kb import extend
    if config.get('chunking'):
        from structured_report import snapshot
        return extend(*snapshot(config,body,manifest))
    if manifest['kb_sha256']!=config['kb_hash']:raise ValueError('Tài liệu đã thay đổi; lập chỉ mục lại.')
    kb=Knowledge([Chunk.model_validate_json(line) for line in body.splitlines()],config['version'],False,config['threshold'],MODEL,1024)
    if config.get('generation')=='grounded':
        from source_context import enrich_context
        kb.chunks=enrich_context(kb.chunks)
    retriever=ReportRetriever(kb);retriever.collection=config['collection'];retriever.activation=config['kb_hash']
    return extend(kb,retriever)

def install_report_routes(api,llm=None):
    from app import ChatCitation,ChatRequest,create_app
    class ReportReply(BaseModel):
        model_config=ConfigDict(extra='forbid')
        status:Literal['answered','fallback','blocked','refused','unavailable']
        answer:str
        citations:list[ChatCitation]
        footer:str
        kb_version:str
        preview:Literal[True]
        qa_validated:Literal[False]
        generation:Literal['grounded','extractive']
        grounding_check:Literal['same_model_probabilistic','exact_quote_only']
    class ReportQuestion(ChatRequest):
        preview_consent:bool=Field(default=False,strict=True)
    @api.get('/api/report/status',response_model=ReportStatusReply,
             responses=api_error_responses(500))
    def status():
        if not CONFIG.exists():return {'available':False,'ready':False,'reviewed':False}
        config=json.loads(CONFIG.read_text(encoding='utf-8'))
        try:generation=generation_mode(config)
        except ValueError:generation=None
        try:kb,_=report_snapshot();ready=True
        except ValueError:ready=False
        return {'available':True,'ready':ready,'reviewed':False,'version':config.get('version'),'indexed':config.get('indexed',0),'total':config.get('total',0),'generation':generation,'chunking':config.get('chunking','legacy_per_block')}
    @api.post('/api/report/chat',response_model=ReportReply,
              responses=api_error_responses(403,422,503))
    async def chat(request:ReportQuestion):
        if not request.preview_consent:raise HTTPException(403,'Cần đồng ý dùng tài liệu chưa kiểm định trong bản báo cáo.')
        try:kb,retriever=await asyncio.to_thread(report_snapshot)
        except ValueError as exc:raise HTTPException(503,str(exc))
        # Reuse the production quote validator and refusal rules, but isolate the candidate.
        # The inner route's first snapshot is the one already checked above.
        # The final snapshot must still rebuild to detect edits during generation.
        first=[(kb,retriever)]
        def current():
            return first.pop() if first else report_snapshot()
        generation=generation_mode(json.loads(CONFIG.read_text(encoding='utf-8'))) if CONFIG.exists() else 'extractive'
        model=llm
        if model is None and generation=='grounded':
            from grounded_generation import GroundedLMStudio
            model=GroundedLMStudio()
        inner=create_app(knowledge=kb,llm=model,retriever=retriever,knowledge_provider=current)
        # The inner chat budget is 100s retrieval + 80s generation. Leave a
        # small margin for the ASGI wrapper and final active-snapshot check.
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=inner),base_url='http://report.local',timeout=190) as client:
            response=await client.post('/api/chat',json={'question':request.question,'context':[x.model_dump() for x in request.context]})
            response.raise_for_status();result=response.json()
        result.update({'preview':True,'qa_validated':False,'generation':generation,'grounding_check':'same_model_probabilistic' if generation=='grounded' else 'exact_quote_only'})
        result['footer']='Bản thử nghiệm báo cáo: tài liệu và ngưỡng truy xuất chưa được kiểm định đầy đủ. '+result['footer']
        return result

async def prepare(version,threshold=.55):
    from kb_release import build_candidate
    from admin_store import AdminStore
    from app import Knowledge,Chunk
    from kb_lifecycle import verify_embedding
    store=AdminStore(os.environ['DATABASE_URL'])
    def candidate_snapshot():
        with store.connect() as db:return build_candidate(db,version)
    body,manifest=await asyncio.to_thread(candidate_snapshot)
    kb=Knowledge([Chunk.model_validate_json(line) for line in body.splitlines()],version,False,threshold,MODEL,1024)
    r=ReportRetriever(kb);r.collection='bao_cao_'+manifest['kb_sha256'][:24]
    await verify_embedding(r);await r.ensure_collection()
    config={'version':version,'kb_hash':manifest['kb_sha256'],'collection':r.collection,'threshold':threshold,'threshold_status':'experimental_not_calibrated','qa_validated':False,'ready':False,'indexed':0,'total':len(kb.chunks)}
    def write():
        temp=CONFIG.with_suffix('.tmp');temp.write_text(json.dumps(config),encoding='utf-8');temp.replace(CONFIG)
    write()
    async with httpx.AsyncClient(timeout=180,headers=r.headers) as client:
        for offset in range(0,len(kb.chunks),8):
            batch=kb.chunks[offset:offset+8]
            ids=[str(uuid5(NAMESPACE_URL,kb.version+':'+c.id)) for c in batch]
            existing=await client.post(f'{r.url}/collections/{r.collection}/points',json={'ids':ids,'with_payload':False,'with_vector':False});existing.raise_for_status()
            found={p['id'] for p in existing.json()['result']}
            missing=[(c,i) for c,i in zip(batch,ids) if i not in found]
            if missing:
                texts=[c.title+'\n'+c.text for c,_ in missing]
                response=await client.post(r.embedding_url+'/embeddings',json={'model':MODEL,'input':texts});response.raise_for_status()
                vectors=response.json()['data']
                if len(vectors)!=len(missing) or any(v['index']!=i or len(v['embedding'])!=1024 for i,v in enumerate(vectors)):raise ValueError('Embedding batch contract mismatch')
                points=[{'id':i,'vector':v['embedding'],'payload':c.model_dump(mode='json')|{'kb_version':kb.version}} for (c,i),v in zip(missing,vectors)]
                response=await client.put(f'{r.url}/collections/{r.collection}/points?wait=true',json={'points':points});response.raise_for_status()
            config['indexed']=offset+len(batch);write()
            if offset%80==0:print(f"Indexed {config['indexed']}/{config['total']}",flush=True)
        def check_fresh_candidate():
            with store.connect() as db:return build_candidate(db,version)[1]
        fresh=await asyncio.to_thread(check_fresh_candidate)
        if fresh['kb_sha256']!=config['kb_hash']:raise ValueError('Source changed during indexing')
        config['ready']=True;write();print('Report RAG ready; QA remains unvalidated.',flush=True)

if __name__=='__main__':
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env')
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--version',required=True);p.add_argument('--threshold',type=float,default=.55)
    args=p.parse_args()
    if not 0<args.threshold<=1:raise ValueError('Invalid threshold')
    asyncio.run(prepare(args.version,args.threshold))
