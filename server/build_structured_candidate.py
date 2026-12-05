"""Build an isolated derivative from an exported reviewed snapshot (CPU only)."""
import json,hashlib,os
import sys
from pathlib import Path
from functools import lru_cache
from importlib.metadata import version
from transformers import AutoTokenizer
from structured_chunking import make_chunks,validate_derived,VERSION

if __name__=='__main__':
    root=Path(__file__).resolve().parent
    folder=root/'infra/runtime/rechunk-v1'
    sources=[json.loads(line) for line in (folder/'source.jsonl').read_text(encoding='utf-8').splitlines()]
    pdf_hashes={s['provenance']['pdf_sha256'] for s in sources}
    parsed_documents=[json.loads(p.read_text(encoding='utf-8')) for p in (root/'infra/runtime/admin-documents').glob('*/parsed/document.json')]
    matching=[d for d in parsed_documents if d['sha256'] in pdf_hashes]
    if len(pdf_hashes)!=1 or len(matching)!=1:raise ValueError('Expected one unambiguous parsed source; multi-document build needs per-source label maps.')
    parsed=matching[0]
    os.environ['HF_HOME']=str(root/'embedding/cache')
    tokenizer=AutoTokenizer.from_pretrained('BAAI/bge-m3',revision='5617a9f61b028005a4858fdac845db406aefb181',cache_dir=str(root/'embedding/cache/hub'),local_files_only=True)
    @lru_cache(maxsize=20000)
    def count(text):return len(tokenizer.encode(text,add_special_tokens=True,truncation=False))
    labels={b['id']:{'label':b['label'],'height':max([abs(p['bbox']['t']-p['bbox']['b']) for p in b['provenance'] if p.get('bbox')] or [0]) or None} for b in parsed['blocks']}
    chunks,parents,aliases=make_chunks(sources,labels,count)
    validate_derived(chunks,sources)
    body='\n'.join(json.dumps(c,ensure_ascii=False,sort_keys=True) for c in chunks)+'\n'
    if '--verify' in sys.argv:
        if body!=(folder/'kb.jsonl').read_text(encoding='utf-8'):raise ValueError('Current algorithm differs from candidate; rebuild before use.')
        print('Regenerated candidate matches; all source content mapped.',flush=True)
        sys.exit(0)
    (folder/'kb.jsonl').write_text(body,encoding='utf-8')
    manifest={'chunking':VERSION,'source_kb_hash':hashlib.sha256((folder/'source.jsonl').read_text(encoding='utf-8').encode()).hexdigest(),
        'kb_sha256':hashlib.sha256(body.encode()).hexdigest(),'source_count':len(sources),'chunk_count':len(chunks),
        'qa_validated':False,'aliases':aliases,'parents':parents,'target_tokens':512,'overlap_tokens':48}
    manifest.update(tokenizer_model='BAAI/bge-m3',tokenizer_revision='5617a9f61b028005a4858fdac845db406aefb181',
        splitter_library='langchain-text-splitters',splitter_version=version('langchain-text-splitters'),
        layout_disease_min_height=12,docling_parse_sha256=hashlib.sha256(json.dumps(parsed,ensure_ascii=False,sort_keys=True).encode()).hexdigest())
    (folder/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'before':len(sources),'after':len(chunks),'max_tokens':max(c['so_token'] for c in chunks),'aliases':aliases,
        'scc_precancer':[{'id':c['id'],'text':c['text'],'title':c['title'],'pages':c['pages']} for c in chunks if 'Tổn thương tiền ung thư' in c['title'] and 'UNG THƯ BIỂU MÔ TẾ BÀO VẢY' in c['title']]},ensure_ascii=False),flush=True)
