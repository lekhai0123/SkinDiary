"""Paired route-switch benchmark with exact output comparison and bounded cache."""
import os,sys,json,time,gc
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
os.environ['DOCLING_DEVICE']='cuda';os.environ['HF_HUB_OFFLINE']='1'
from ocr.parse_pdf import configure,make_converter,document_items
configure()
import torch
PDF=ROOT/'infra/runtime/admin-documents/62b05c77-21ae-4ff1-8f12-3886d83a2a9a/source.pdf'
OUT=ROOT/'experiments/converter-reuse-2026-10-12.json'
result={'sequence':[('native',315),('hybrid',64),('native',316),('hybrid',64),('native',315),('hybrid',64)],'runs':[]}
def sig(doc):
 return [(x.label.value,getattr(x,'text',''),[p.page_no for p in x.prov]) for x,_ in document_items(doc)]
for capacity in [1,2,1,2]:
 cache={};run={'capacity':capacity,'steps':[]};result['runs'].append(run)
 for route,page in result['sequence']:
  start=time.perf_counter()
  converter=None
  if route not in cache:
   if len(cache)>=capacity:
    cache.pop(next(iter(cache)));gc.collect();torch.cuda.empty_cache()
   cache[route]=make_converter(route)
  converter=cache[route]
  converted=converter.convert(PDF,page_range=(page,page));torch.cuda.synchronize()
  step={'route':route,'page':page,'seconds':time.perf_counter()-start,'signature':sig(converted.document),'allocated_MiB':torch.cuda.memory_allocated()/2**20,'reserved_MiB':torch.cuda.memory_reserved()/2**20}
  run['steps'].append(step)
  print(json.dumps({k:v for k,v in step.items() if k!='signature'}),flush=True)
  del converted;converter=None;gc.collect()
  OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
 run['total_seconds']=sum(s['seconds'] for s in run['steps']);cache.clear();gc.collect();torch.cuda.empty_cache()
result['same_outputs']=all([s['signature'] for s in r['steps']]==[s['signature'] for s in result['runs'][0]['steps']] for r in result['runs'][1:])
result['complete']=True;OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'totals':[(r['capacity'],r['total_seconds']) for r in result['runs']],'same_outputs':result['same_outputs']}),flush=True)
