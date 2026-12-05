"""Compare real page batches and retain output/timings for quality review."""
import gc,json,os,re,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
os.environ['DOCLING_DEVICE']='cuda';os.environ['HF_HUB_OFFLINE']='1'
from ocr.parse_pdf import configure,make_converter
configure()
import torch
from docling.datamodel.settings import settings
from docling.datamodel.base_models import InputFormat
settings.debug.profile_pipeline_timings=True
LATENCY_ONLY='--latency-only' in sys.argv
OUT=ROOT/('experiments/parse-latency-2026-10-12' if LATENCY_ONLY else 'experiments/parse-profiles-2026-10-12');OUT.mkdir(exist_ok=True)
PDF=ROOT/'infra/runtime/admin-documents/62b05c77-21ae-4ff1-8f12-3886d83a2a9a/source.pdf'
# Native text batch, table batch, image/diagram batch, known missing-content page.
CASES=[('native',315,322),('native',11,15),('hybrid',52,54),('hybrid',64,64)]
PROFILES=([('baseline_omp1',2,1,4,'1',.5),('baseline_omp1_poll05',2,1,4,'1',.05)] if LATENCY_ONLY else
          [('baseline',2,1,4,None,.5),('batch4_table2',4,2,8,None,.5),('batch4_table2_omp1',4,2,8,'1',.5)])
result={'cases':CASES,'profiles':[],'timings_note':'stage timers may overlap; not additive wall-clock; cold conversion separate'}
def save(): (OUT/'results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
def signatures(document):
    pages={}
    for item,_ in document.iterate_items(traverse_pictures=True):
        label=item.label.value
        text=item.export_to_markdown(document) if label=='table' else getattr(item,'text','')
        record={'label':label,'text':re.sub(r'\s+',' ',text).strip()}
        if label=='table':
            record['table']=item.data.model_dump(mode='json')
        for prov in item.prov: pages.setdefault(str(prov.page_no),[]).append(record)
    return pages
try:
    for name,layout,table,queue,omp,poll in PROFILES:
        if omp is None: os.environ.pop('OMP_THREAD_LIMIT',None)
        else:os.environ['OMP_THREAD_LIMIT']=omp
        profile={'name':name,'layout_batch':layout,'table_batch':table,'queue':queue,'tesseract_omp_limit':omp,'poll_seconds':poll,'runs':[]}
        result['profiles'].append(profile);save()
        converters={}
        for route,start,end in CASES:
            if route not in converters:
                converter=make_converter(route)
                options=converter.format_to_options[InputFormat.PDF].pipeline_options
                options.layout_batch_size=layout;options.table_batch_size=table;options.queue_max_size=queue
                options.batch_polling_interval_seconds=poll
                converters[route]=converter
                cold=time.perf_counter();warm=converter.convert(PDF,page_range=(start,start));torch.cuda.synchronize()
                profile.setdefault('cold',{})[route]=time.perf_counter()-cold
                del warm
            converter=converters[route];times=[]
            for repeat in range(2):
                torch.cuda.reset_peak_memory_stats();tick=time.perf_counter()
                converted=converter.convert(PDF,page_range=(start,end));torch.cuda.synchronize()
                elapsed=time.perf_counter()-tick;times.append(elapsed)
                sig=signatures(converted.document)
                artifact={'document':converted.document.export_to_dict(),'signature':sig,
                          'timings':{key:item.model_dump(mode='json') for key,item in converted.timings.items()}}
                (OUT/f'{name}-{route}-{start}-{end}-{repeat}.json').write_text(json.dumps(artifact,ensure_ascii=False,indent=2),encoding='utf-8')
                run={'route':route,'range':[start,end],'repeat':repeat,'seconds':elapsed,
                     'status':converted.status.value,'allocated_MiB':torch.cuda.max_memory_allocated()/2**20,
                     'reserved_MiB':torch.cuda.max_memory_reserved()/2**20,
                     'text_characters':sum(len(r['text']) for records in sig.values() for r in records),
                     'timings_seconds':{key:sum(item.times) for key,item in converted.timings.items()}}
                profile['runs'].append(run);save();print(json.dumps({'profile':name,**run}),flush=True)
                del converted,artifact;gc.collect()
        converters.clear();del converter;gc.collect();torch.cuda.empty_cache()
    result['complete']=True;save()
except Exception as error:
    result['error']=str(error);save();raise
