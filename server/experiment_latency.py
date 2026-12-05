"""Opt-in public SCC latency diagnostic; logs timings, never personal chats."""
import asyncio,json,time,threading,subprocess
from pathlib import Path
import httpx
import app,report_rag
from fastapi import FastAPI

async def main():
    events=[];resources=[];stop=threading.Event()
    started=time.perf_counter()
    def sample():
        import psutil
        while not stop.is_set():
            row={'second':round(time.perf_counter()-started,2),'cpu_percent':psutil.cpu_percent(),
                 'ram_percent':psutil.virtual_memory().percent,'available_ram_mb':round(psutil.virtual_memory().available/1024**2)}
            try:
                result=subprocess.run(['nvidia-smi','--query-gpu=utilization.gpu,utilization.memory,memory.used,memory.total,power.draw','--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=3)
                row['gpu_csv']=result.stdout.strip()
            except (OSError,subprocess.TimeoutExpired):pass
            resources.append(row);stop.wait(1)
    thread=threading.Thread(target=sample,daemon=True);thread.start()
    original_snapshot=report_rag.report_snapshot
    def snapshot():
        start=time.perf_counter()
        try:return original_snapshot()
        finally:events.append({'stage':'kb_snapshot','seconds':round(time.perf_counter()-start,4)})
    report_rag.report_snapshot=snapshot
    original_post=httpx.AsyncClient.post
    async def post(self,url,*args,**kwargs):
        stage=('embedding' if str(url).endswith('/embeddings') else 'qdrant' if str(url).endswith('/points/query') else 'llm' if str(url).endswith('/api/v1/chat') else None)
        start=time.perf_counter()
        response=await original_post(self,url,*args,**kwargs)
        if stage:
            row={'stage':stage,'seconds':round(time.perf_counter()-start,4),'http_status':response.status_code}
            if stage=='llm':
                body=response.json();row['stats']=body.get('stats',{})
                row['stats_keys']=list(body.get('stats',{}))
                row['output_characters']=sum(len(o.get('content','')) for o in body.get('output',[]) if o.get('type')=='message')
            events.append(row)
        return response
    httpx.AsyncClient.post=post
    api=FastAPI();report_rag.install_report_routes(api)
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api),base_url='http://diagnostic',timeout=120) as client:
            response=await client.post('/api/report/chat',json={'question':'Bệnh SCC là gì?','preview_consent':True})
        data={'question':'Bệnh SCC là gì?','wall_seconds':round(time.perf_counter()-started,3),
              'events':events,'resources':resources,'status':response.json().get('status')}
        Path('experiments/latency-scc.json').write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding='utf-8')
        print(json.dumps({k:v for k,v in data.items() if k!='resources'},ensure_ascii=False,indent=2),flush=True)
        print(json.dumps({'resource_start':resources[:2],'resource_end':resources[-2:]},ensure_ascii=False),flush=True)
    finally:
        stop.set();thread.join(timeout=4)

if __name__=='__main__':asyncio.run(main())
