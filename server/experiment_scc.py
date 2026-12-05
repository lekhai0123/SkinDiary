"""Public terminology diagnostic, never logs personal health data."""
import asyncio,json
from pathlib import Path
import app
import httpx,time
from report_rag import report_snapshot

async def main():
    kb,r=report_snapshot()
    matches=[c for c in kb.chunks if 'SCC' in c.text or 'squamous' in c.text.lower()]
    rankings={}
    for q in ['Bệnh SCC là gì?', 'Ung thư biểu mô tế bào vảy là gì?', 'Ung thư tế bào gai SCC là gì?']:
        rankings[q]=[dict(id=c.id,text=c.text,title=c.title,pages=c.pages,score=s) for c,s in await r.rank(q)]
    data={'threshold':kb.threshold,'matches':[c.model_dump(mode='json') for c in matches],'rankings':rankings}
    Path('experiments/scc-diagnostic.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'top_matches':{q:[{'id':c['id'],'score':c['score']} for c in rows] for q,rows in rankings.items()}},ensure_ascii=False),flush=True)
    from fastapi import FastAPI
    from report_rag import install_report_routes
    api=FastAPI();install_report_routes(api)
    start=time.perf_counter()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api),base_url='http://test',timeout=120) as client:
        result=await client.post('/api/report/chat',json={'question':'Bệnh SCC là gì?','preview_consent':True})
    data['response']=result.json();data['elapsed_seconds']=round(time.perf_counter()-start,2)
    Path('experiments/scc-fixed.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'response':data['response'],'elapsed_seconds':data['elapsed_seconds']},ensure_ascii=False),flush=True)

if __name__=='__main__':asyncio.run(main())
