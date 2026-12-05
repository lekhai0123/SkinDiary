"""Reproducible local FP32 benchmark; does not modify KB or retrieval policy."""
import gc
import json
import statistics
import time
from pathlib import Path
import subprocess
import torch
from transformers import AutoModel, AutoModelForSequenceClassification, AutoTokenizer

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'experiments/device-benchmark-2026-10-12.json'
QUESTIONS = ['SCC là gì?', 'Các loại tổn thương tiền ung thư của SCC là gì?',
             'Nguyên nhân gây mụn trứng cá?', 'Bệnh ghẻ lây qua đường nào?',
             'Triệu chứng viêm da cơ địa?', 'Dấu hiệu bệnh vảy nến?']
result = {'precision': 'float32', 'warmup_runs': 1, 'repeats': 3,
          'timing': 'tokenization, forward, pooling/scoring, device-to-CPU; excludes HTTP and loading',
          'questions': QUESTIONS, 'groups': [], 'loads': []}

def save():
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')

def gpu_snapshot():
    return subprocess.check_output(['nvidia-smi', '--query-gpu=memory.used,memory.free',
                                   '--format=csv,noheader,nounits'], text=True).strip()

def sync(device):
    if device == 'cuda': torch.cuda.synchronize()

def measure(label, device, count, tokens, fn):
    fn()  # warm up exact shape and complete pipeline
    sync(device)
    if device == 'cuda': torch.cuda.reset_peak_memory_stats()
    times = []
    value = None
    for _ in range(3):
        sync(device); start = time.perf_counter()
        value = fn()
        sync(device); times.append(time.perf_counter() - start)
    group = {'label': label, 'device': device, 'items_per_run': count,
             'input_tokens': tokens, 'seconds': times, 'median_seconds': statistics.median(times),
             'items_per_second': count / statistics.median(times), 'gpu_total_used_free_MiB': gpu_snapshot()}
    if device == 'cuda':
        group.update(cuda_peak_allocated_MiB=torch.cuda.max_memory_allocated()/2**20,
                     cuda_peak_reserved_MiB=torch.cuda.max_memory_reserved()/2**20)
    result['groups'].append(group); save()
    print(json.dumps(group, ensure_ascii=False), flush=True)
    return value

def unload(model):
    del model
    gc.collect(); torch.cuda.empty_cache()

def main():
    rows = [json.loads(s) for s in (ROOT/'infra/runtime/rechunk-v1/kb.jsonl').read_text(encoding='utf-8').splitlines()]
    start = time.perf_counter()
    tok = AutoTokenizer.from_pretrained('BAAI/bge-m3', revision='5617a9f61b028005a4858fdac845db406aefb181',
            cache_dir=str(ROOT/'embedding/cache/hub'), local_files_only=True)
    eligible = [(r, len(tok.encode(r['title']+'\n'+r['text']))) for r in rows if len(r['text'])>150]
    eligible = [(r,n) for r,n in eligible if 256 <= n <= 600]
    picked = [eligible[i*(len(eligible)-1)//19] for i in range(20)]
    docs = [r['title']+'\n'+r['text'] for r,n in picked]
    result['documents'] = [{'id':r['id'], 'pages':r['pages'], 'tokens':n} for r,n in picked]
    result['gpu'] = torch.cuda.get_device_name()
    result['cpu_threads_embedding'] = 4; result['cpu_threads_reranker'] = 2
    torch.set_num_threads(4)
    model = AutoModel.from_pretrained('BAAI/bge-m3', revision='5617a9f61b028005a4858fdac845db406aefb181',
            cache_dir=str(ROOT/'embedding/cache/hub'), local_files_only=True, weights_only=True).eval()
    result['loads'].append({'model':'bge-m3', 'cpu_load_seconds':time.perf_counter()-start})
    outputs = {}
    for device in ['cpu','cuda']:
        start=time.perf_counter(); model.to(device); sync(device)
        result['loads'].append({'model':'bge-m3','device':device,'move_seconds':time.perf_counter()-start})
        def embed(texts):
            batch=tok(texts,padding=True,truncation=False,return_tensors='pt').to(device)
            with torch.inference_mode():
                return torch.nn.functional.normalize(model(**batch).last_hidden_state[:,0],p=2,dim=1).cpu()
        def questions():
            return torch.cat([embed([q]) for q in QUESTIONS])
        outputs[device]=measure('question_6_sequential_batch1',device,6,[len(tok.encode(q)) for q in QUESTIONS],questions)
        for batch_size in [1,2,8]:
            def documents():
                return torch.cat([embed(docs[i:i+batch_size]) for i in range(0,8,batch_size)])
            measure(f'documents_8_batch{batch_size}',device,8,[n for r,n in picked[:8]],documents)
    result['embedding_cpu_gpu_min_cosine']=torch.nn.functional.cosine_similarity(outputs['cpu'],outputs['cuda']).min().item()
    del model, outputs; gc.collect(); torch.cuda.empty_cache(); save()
    torch.set_num_threads(2)
    start=time.perf_counter()
    tok=AutoTokenizer.from_pretrained('BAAI/bge-reranker-v2-m3',revision='953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e',cache_dir=str(ROOT/'reranker/cache/hub'),local_files_only=True)
    model=AutoModelForSequenceClassification.from_pretrained('BAAI/bge-reranker-v2-m3',revision='953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e',cache_dir=str(ROOT/'reranker/cache/hub'),local_files_only=True,weights_only=True).eval()
    result['loads'].append({'model':'bge-reranker-v2-m3','cpu_load_seconds':time.perf_counter()-start})
    scores={}
    for device in ['cpu','cuda']:
        model.to(device); sync(device)
        for count in [4,20]:
            def rank():
                # Matches service: validate/tokenize all pairs, forward one pair at a time.
                pairs=[tok(QUESTIONS[1],d,truncation=False,return_tensors='pt') for d in docs[:count]]
                assert all(p['input_ids'].shape[1]<=2048 for p in pairs)
                values=[]
                with torch.inference_mode():
                    for pair in pairs:
                        values.append(torch.sigmoid(model(**pair.to(device)).logits.float().reshape(-1)[0]).item())
                return values
            scores[(device,count)]=measure(f'rerank_{count}_sequential_batch1',device,count,[len(tok.encode(QUESTIONS[1],d)) for d in docs[:count]],rank)
    result['reranker_cpu_gpu_max_score_difference']=max(abs(a-b) for a,b in zip(scores[('cpu',20)],scores[('cuda',20)]))
    result['complete']=True; save()

if __name__=='__main__':
    try: main()
    except Exception as error:
        result['error']=str(error); save(); raise
