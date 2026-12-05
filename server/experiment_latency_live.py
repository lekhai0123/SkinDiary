"""Public SCC smoke test against the actual phone API listener."""
import json,time
from pathlib import Path
import httpx

start=time.perf_counter()
r=httpx.post('http://127.0.0.1:8765/api/report/chat',json={'question':'Bệnh SCC là gì?','preview_consent':True},timeout=100)
r.raise_for_status()
body=r.json()
result={'wall_seconds':round(time.perf_counter()-start,3),'response':body}
Path('experiments/latency-scc-live.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'wall_seconds':result['wall_seconds'],'status':body['status'],'pages':[c['pages'] for c in body['citations']]},ensure_ascii=False))
