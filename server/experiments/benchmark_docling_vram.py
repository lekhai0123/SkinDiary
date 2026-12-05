"""CUDA Docling + CPU Tesseract measurements on public source pages, no KB writes."""
import ctypes
import gc
import json
import os
import sys
import threading
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
os.environ['DOCLING_DEVICE']='cuda'
os.environ['HF_HUB_OFFLINE']='1'
from ocr.parse_pdf import configure,make_converter,preflight
configure()
import torch

HYBRID_ONLY='--hybrid-only' in sys.argv
OUT=ROOT/('experiments/docling-hybrid-vram-2026-10-12.json' if HYBRID_ONLY else 'experiments/docling-vram-2026-10-12.json')
PDF=ROOT/'infra/runtime/admin-documents/62b05c77-21ae-4ff1-8f12-3886d83a2a9a/source.pdf'
nvml=ctypes.WinDLL('nvml.dll')
class Memory(ctypes.Structure):
    _fields_=[('total',ctypes.c_ulonglong),('free',ctypes.c_ulonglong),('used',ctypes.c_ulonglong)]
assert nvml.nvmlInit_v2()==0
handle=ctypes.c_void_p()
assert nvml.nvmlDeviceGetHandleByIndex_v2(0,ctypes.byref(handle))==0
def used():
    m=Memory();assert nvml.nvmlDeviceGetMemoryInfo(handle,ctypes.byref(m))==0
    return m.used/2**20

baseline=used()
result={'gpu':torch.cuda.get_device_name(),'docling_device':'cuda','ocr_engine':'Tesseract CLI CPU',
        'gpu_memory_scope':'NVML whole GPU sampled every 100ms; incremental peak relative to pre-converter baseline',
        'cases':[],'baseline_gpu_used_MiB':baseline}
def save(): OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
stop=threading.Event();memory_samples=[]
def monitor():
    while not stop.wait(.1): memory_samples.append(used())
thread=threading.Thread(target=monitor,daemon=True);thread.start()

def run():
    start=time.perf_counter();routes=preflight(PDF,'auto')
    result['preflight_seconds']=time.perf_counter()-start
    result['route_counts']={route:sum(p['route']==route for p in routes) for route in ['native','hybrid','full']}
    save()
    for route in (['hybrid'] if HYBRID_ONLY else ['native','full']):
        start=time.perf_counter();converter=make_converter(route)
        result.setdefault('converter_creation_seconds',{})[route]=time.perf_counter()-start
        for index,page in enumerate([38,52,64,126] if HYBRID_ONLY else [315,316,379,64]):
            torch.cuda.reset_peak_memory_stats()
            sample_start=len(memory_samples);start=time.perf_counter()
            converted=converter.convert(PDF,page_range=(page,page))
            torch.cuda.synchronize()
            elapsed=time.perf_counter()-start
            text=converted.document.export_to_markdown()
            item={'route':route,'page':page,'seconds':elapsed,'first_conversion_includes_lazy_model_load':index==0,
                  'status':converted.status.value,'characters':len(text),
                  'torch_peak_allocated_MiB':torch.cuda.max_memory_allocated()/2**20,
                  'torch_peak_reserved_MiB':torch.cuda.max_memory_reserved()/2**20,
                  'gpu_global_peak_MiB':max(memory_samples[sample_start:]+[used()])}
            result['cases'].append(item);save();print(json.dumps(item),flush=True)
            del converted,text;gc.collect()
        del converter;gc.collect();torch.cuda.empty_cache()
        result.setdefault('after_route_cleanup_gpu_MiB',{})[route]=used();save()
    result['gpu_global_peak_MiB']=max(memory_samples+[used()])
    result['gpu_incremental_peak_MiB']=result['gpu_global_peak_MiB']-result['baseline_gpu_used_MiB']
    result['complete']=True;save()

try:run()
except Exception as error:
    result['error']=str(error);save();raise
finally:
    stop.set();thread.join(timeout=2);nvml.nvmlShutdown()
