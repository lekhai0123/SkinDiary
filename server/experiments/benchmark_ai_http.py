"""Check GPU API latency and simultaneous residency; stop only our temporary reranker."""
import json
import statistics
import subprocess
import time
from pathlib import Path
import httpx

ROOT=Path(__file__).resolve().parents[1]
PATH=ROOT/'experiments/device-benchmark-2026-10-12.json'
result=json.loads(PATH.read_text(encoding='utf-8'))
rows={r['id']:r for r in map(json.loads,(ROOT/'infra/runtime/rechunk-v1/kb.jsonl').read_text(encoding='utf-8').splitlines())}
docs=[{'id':d['id'],'text':rows[d['id']]['title']+'\n'+rows[d['id']]['text']} for d in result['documents']]
client=httpx.Client(timeout=180)

def ready(url):
    deadline=time.monotonic()+180
    while time.monotonic()<deadline:
        try:
            r=client.get(url);r.raise_for_status();return r.json()
        except httpx.HTTPError: time.sleep(1)
    raise RuntimeError('Service health timeout')

def timed(label,url,payload):
    values=[]
    for i in range(4):
        start=time.perf_counter();response=client.post(url,json=payload);response.raise_for_status()
        response.json()
        if i: values.append(time.perf_counter()-start)
    item={'label':label,'seconds':values,'median_seconds':statistics.median(values)}
    print(json.dumps(item),flush=True);return item

try:
    client.get('http://127.0.0.1:8768/health',timeout=2).raise_for_status()
except httpx.HTTPError: pass
else: raise RuntimeError('Do not replace an existing reranker service')

with (ROOT/'infra/runtime/reranker-benchmark.log').open('w',encoding='utf-8') as log:
    process=subprocess.Popen([__import__('os').environ.get('DATN_PYTHON',__import__('sys').executable),'-m','uvicorn','reranker.service:app','--host','127.0.0.1','--port','8768','--no-access-log'],cwd=ROOT,stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        health=ready('http://127.0.0.1:8766/health')
        assert health['device']=='cuda'
        rank_health=ready('http://127.0.0.1:8768/health')
        result['http_gpu_checks']=[
            timed('embedding_question_batch1','http://127.0.0.1:8766/v1/embeddings',{'model':'BAAI/bge-m3','input':result['questions'][1]}),
            timed('embedding_documents_batch2','http://127.0.0.1:8766/v1/embeddings',{'model':'BAAI/bge-m3','input':[d['text'] for d in docs[:2]]}),
            timed('reranker_20','http://127.0.0.1:8768/rerank',{'model':rank_health['model'],'revision':rank_health['revision'],'query':result['questions'][1],'documents':docs})]
        result['all_three_models_resident_gpu']=subprocess.check_output(['nvidia-smi','--query-gpu=memory.total,memory.used,memory.free','--format=csv,noheader,nounits'],text=True).strip()
        PATH.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        print('All three models resident GPU total,used,free MiB:',result['all_three_models_resident_gpu'],flush=True)
    finally:
        process.terminate();process.wait(timeout=30);client.close()
