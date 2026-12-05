"""Development retrieval evaluation in a temporary Qdrant collection; never publishes."""
import asyncio,json,os
from pathlib import Path
from uuid import uuid4,uuid5,NAMESPACE_URL
import httpx
from dotenv import load_dotenv

ROOT=Path(__file__).parent
load_dotenv(ROOT/'.env')

async def evaluate():
    directory=ROOT/'kb/ban_thao'
    chunks=[json.loads(line) for line in (directory/'build/kb.jsonl').read_text(encoding='utf-8').splitlines() if line]
    cases=json.loads((directory/'cau_hoi_phat_trien.json').read_text(encoding='utf-8'))['cau_hoi']
    collection='kiem_thu_kb_'+uuid4().hex
    url=os.environ['QDRANT_URL'].rstrip('/')
    headers={'api-key':os.environ['QDRANT_API_KEY']}
    results=[]
    async with httpx.AsyncClient(timeout=120) as client:
        async def vector(text):
            response=await client.post(os.environ['EMBEDDING_URL'].rstrip('/')+'/embeddings',json={'model':'BAAI/bge-m3','input':text})
            response.raise_for_status();v=response.json()['data'][0]['embedding']
            if len(v)!=1024:raise ValueError('Embedding dimension mismatch')
            return v
        async def qdrant(method,path,body=None):
            response=await client.request(method,url+path,headers=headers,json=body)
            response.raise_for_status()
            return response.json()
        try:
            await qdrant('PUT','/collections/'+collection,{'vectors':{'size':1024,'distance':'Cosine'}})
            for chunk in chunks:
                point={'id':str(uuid5(NAMESPACE_URL,chunk['id'])),'vector':await vector(chunk['title']+'\n'+chunk['text']),
                    'payload':{'ma_tai_lieu':chunk['ma_tai_lieu'],'ma_doan':chunk['id'],'ban_thao':True}}
                await qdrant('PUT','/collections/'+collection+'/points?wait=true',{'points':[point]})
            for case in cases:
                if case['loai']=='guardrail':continue
                response=await qdrant('POST','/collections/'+collection+'/points/query',
                    {'query':await vector(case['cau_hoi']),'limit':4,'with_payload':True})
                points=response['result']['points']
                retrieved=[p['payload']['ma_tai_lieu'] for p in points]
                rank=next((i+1 for i,id in enumerate(retrieved) if id in case['tai_lieu_mong_doi']),None)
                results.append(case|{'tai_lieu_truy_hoi':retrieved,'diem':[p['score'] for p in points],'hang_dung':rank})
        finally:
            await qdrant('DELETE','/collections/'+collection)
    answerable=[r for r in results if r['loai']=='truy_hoi']
    report={'loai_bo_cau_hoi':'development-only-not-held-out','da_xac_nhan_y_khoa':False,
        'so_doan':len(chunks),'so_cau_truy_hoi':len(answerable),
        'recall_at_4':sum(r['hang_dung'] is not None for r in answerable)/len(answerable),
        'mrr_at_4':sum(1/r['hang_dung'] if r['hang_dung'] else 0 for r in answerable)/len(answerable),
        'nguong_duoc_chon':None,'ket_qua':results}
    (directory/'build/ket_qua_truy_hoi.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='ket_qua'},ensure_ascii=False,indent=2))

if __name__=='__main__':asyncio.run(evaluate())
