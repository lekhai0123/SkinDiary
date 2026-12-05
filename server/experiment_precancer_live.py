"""Public terminology regression against the phone API, sequential requests."""
import json,time,httpx
from pathlib import Path
rows=[]
for question in ['các loại tổn thương tiền ung thư của SCC','Bệnh SCC là gì?']:
    started=time.perf_counter()
    response=httpx.post('http://127.0.0.1:8765/api/report/chat',json={'question':question,'preview_consent':True},timeout=100)
    response.raise_for_status();body=response.json()
    row={'question':question,'seconds':round(time.perf_counter()-started,2),'response':body}
    rows.append(row)
    print(json.dumps({'question':question,'seconds':row['seconds'],'status':body['status'],'answer':body['answer'],'pages':[c['pages'] for c in body['citations']]},ensure_ascii=False),flush=True)
    Path('experiments/precancer-live.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
