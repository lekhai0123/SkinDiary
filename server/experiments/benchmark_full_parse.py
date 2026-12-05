"""Isolated full-book CUDA parse, progress/ETA trace and GPU peak sampling."""
import ctypes,json,os,sys,threading,time,traceback
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
os.environ['DOCLING_DEVICE']='cuda';os.environ['HF_HUB_OFFLINE']='1'
import ocr.parse_pdf as parser
OUT=ROOT/'experiments/full-parse-2026-10-16';OUT.mkdir(exist_ok=True)
SOURCE=ROOT/'infra/runtime/admin-documents/62b05c77-21ae-4ff1-8f12-3886d83a2a9a'
metadata=json.loads((SOURCE/'parsed/document.json').read_text(encoding='utf-8'))['source']
trace=OUT/'progress-events.jsonl'
events=[json.loads(line) for line in trace.read_text(encoding='utf-8').splitlines()] if trace.exists() else []
existing_parts=len(list((OUT/'parsed/parts').glob('*.json')))
write=parser.atomic_json
def record(path,body):
    write(path,body)
    if path.name=='progress.json':
        events.append(dict(body))
        with (OUT/'progress-events.jsonl').open('a',encoding='utf-8') as log:
            log.write(json.dumps(body,ensure_ascii=False)+'\n')
parser.atomic_json=record
nvml=ctypes.WinDLL('nvml.dll')
class Memory(ctypes.Structure):
    _fields_=[('total',ctypes.c_ulonglong),('free',ctypes.c_ulonglong),('used',ctypes.c_ulonglong)]
assert nvml.nvmlInit_v2()==0
handle=ctypes.c_void_p();assert nvml.nvmlDeviceGetHandleByIndex_v2(0,ctypes.byref(handle))==0
def gpu_used():
    m=Memory();assert nvml.nvmlDeviceGetMemoryInfo(handle,ctypes.byref(m))==0
    return m.used/2**20
baseline=gpu_used();samples=[];stop=threading.Event()
def monitor():
    while not stop.wait(.2):samples.append(gpu_used())
thread=threading.Thread(target=monitor,daemon=True);thread.start()
start=time.perf_counter()
try:
    report,cached=parser.parse(SOURCE/'source.pdf',OUT/'parsed',source=metadata)
    by_id={b['id']:b for b in report['blocks']}
    for c in report['chunks']:
        assert by_id[c['block_id']]['text'][c['start']:c['end']]==c['text']
        assert 1<=c['tokens']<=384 and not c['verified'] and c['provenance']
    complete_pages={p['page_no'] for b in report['blocks'] for p in b['provenance']}
    assert complete_pages|set(report['empty_pages_requiring_review'])==set(range(1,len(report['pages'])+1))
    page64=[b for b in report['blocks'] if any(p['page_no']==64 for p in b['provenance'])]
    assert any('Bệnh nhân đang điều trị ENL' in b['text'] for b in page64)
    chunking=[e for e in events if e['phase']=='chunking']
    eta_checks=[]
    if chunking:
        extraction_end=chunking[0]['elapsed_seconds']
        for e in events[:events.index(chunking[0])+1]:
            if 'last_batch_seconds' not in e or e.get('eta',{}).get('status')!='estimated':continue
            remaining=extraction_end-e['elapsed_seconds']
            if remaining<30:continue
            eta=e['eta'];mid=(eta['lower_seconds']+eta['upper_seconds'])/2
            eta_checks.append({'completed_pages':e['completed_pages'],'actual_remaining_seconds':remaining,
                'lower_seconds':eta['lower_seconds'],'upper_seconds':eta['upper_seconds'],
                'relative_midpoint_error':abs(mid-remaining)/remaining,
                'within_interval':eta['lower_seconds']<=remaining<=eta['upper_seconds']})
    result={'purpose':'engineering benchmark, not published KB or medical validation','cached':cached,
        'wall_seconds':time.perf_counter()-start,'parser_seconds':report['seconds'],
        'resumed_from_parts':existing_parts,'initial_extraction_seconds':chunking[0]['elapsed_seconds'] if chunking else None,
        'gpu_memory_scope':'current resume process only' if existing_parts else 'full fresh run',
        'pages':len(report['pages']),'blocks':len(report['blocks']),'chunks':len(report['chunks']),
        'empty_pages':report['empty_pages_requiring_review'],'issues':len(report['issues']),
        'page64_blocks':len(page64),'all_offsets_valid':True,'all_chunks_unverified':True,
        'gpu_baseline_MiB':baseline,'gpu_peak_MiB':max(samples+[gpu_used()]),'eta_checks':eta_checks}
    (OUT/'verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='eta_checks'},ensure_ascii=False),flush=True)
except BaseException:
    (OUT/'failure.txt').write_text(traceback.format_exc(),encoding='utf-8')
    (OUT/'failure-metrics.json').write_text(json.dumps({'wall_seconds':time.perf_counter()-start,
        'gpu_baseline_MiB':baseline,'gpu_peak_MiB':max(samples+[gpu_used()]),
        'resumed_from_parts':existing_parts}),encoding='utf-8')
    raise
finally:
    stop.set();thread.join(timeout=2);nvml.nvmlShutdown()
