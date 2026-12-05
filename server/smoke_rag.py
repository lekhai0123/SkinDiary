"""Real BGE-M3 -> Qdrant -> Gemma test with an isolated non-medical corpus."""
import argparse
import asyncio
import json
import re
import statistics
import time
from uuid import uuid4
import httpx
from app import Knowledge, LMStudio, create_app
from vector_store import QdrantKnowledge
from reranking import retrieval_config
from smoke_preflight import require_loaded_model
from test_app import CHUNK

async def run(rounds=3, concurrency=2):
    distractor=CHUNK.model_copy(update={
        'id':'fixture-distractor','title':'Ghi chú đồng bộ ảnh',
        'text':'Các thiết bị thử nghiệm có thể đồng bộ bản xem trước theo kích thước màn hình.'})
    question='Nhật ký thử nghiệm dùng mã màu gì?'
    kb=Knowledge([CHUNK,distractor],'engineering-'+uuid4().hex,True,.01,'BAAI/bge-m3',1024,
                retrieval_config=retrieval_config('rerank'))
    llm=LMStudio()
    await require_loaded_model(llm)
    vector=QdrantKnowledge(kb);vector.collection='engineering_bge_'+uuid4().hex
    try:
        await vector.index()
        ranking=await vector.rank(question)
        assert ranking and ranking[0][0].id==CHUNK.id, {
            'top_ids':[chunk.id for chunk,_ in ranking]}
        api=create_app(kb,llm,retriever=vector)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api),base_url='http://fixture') as client:
            started=time.perf_counter()
            measured=[]
            for _ in range(rounds):
                async def send_one():
                    request_started=time.perf_counter()
                    response=await client.post('/api/chat',json={'question':question})
                    return response,time.perf_counter()-request_started
                measured.extend(await asyncio.gather(*(send_one() for _ in range(concurrency))))
            elapsed=time.perf_counter()-started
        results=[]
        latencies=[]
        for response,latency in measured:
            response.raise_for_status()
            result=response.json()
            assert result['status']=='answered',result['status']
            assert result['citations'] and result['citations'][0]['id']==CHUNK.id
            answer_text=re.sub(r'\s*\[\d+\]','',result['answer']).strip()
            assert answer_text and answer_text in CHUNK.text
            assert all(citation['quote'] in CHUNK.text for citation in result['citations'])
            results.append(result)
            latencies.append(latency)
        sorted_latencies=sorted(latencies)
        p95_index=max(0,min(len(sorted_latencies)-1,int(len(sorted_latencies)*0.95+0.999999)-1))
        print(json.dumps({'embedding':'BAAI/bge-m3','vector_database':'Qdrant','reranker':'BAAI/bge-reranker-v2-m3',
                          'retrieval_mode':'rerank','llm':'gemma-4-e2b-it',
                          'candidate_count':len(ranking),'reranked_top_id':ranking[0][0].id,
                          'concurrent_requests':len(results),'supported_citations':[len(r['citations']) for r in results],
                          'rounds':rounds,'concurrency':concurrency,
                          'per_request_seconds':[round(x,3) for x in latencies],
                          'median_request_seconds':round(statistics.median(latencies),3),
                          'p95_request_seconds':round(sorted_latencies[p95_index],3),
                          'max_request_seconds':round(max(latencies),3),
                          'elapsed_seconds':round(elapsed,3),'passed':True}))
    finally:
        async with httpx.AsyncClient(headers=vector.headers) as client:
            response=await client.delete(vector.url+'/collections/'+vector.collection)
            response.raise_for_status()

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rounds',type=int,default=3)
    parser.add_argument('--concurrency',type=int,default=2)
    args=parser.parse_args()
    if not 1<=args.rounds<=100 or not 1<=args.concurrency<=4:
        parser.error('--rounds must be 1..100 and --concurrency must be 1..4 (LM Studio parallel limit)')
    asyncio.run(run(args.rounds,args.concurrency))
