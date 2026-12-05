import json,collections
from pathlib import Path
import app
from report_rag import report_snapshot,CONFIG
from kb_release import build_candidate
from admin_store import AdminStore
import os
config=json.loads(CONFIG.read_text(encoding='utf-8'))
with AdminStore(os.environ['DATABASE_URL']).connect() as db:
    body,manifest=build_candidate(db,config['version'])
    docs=db.execute('SELECT ma_tai_lieu,noi_dung FROM tai_lieu WHERE ma_phien_ban=%s',(config['version'],)).fetchall()
out=Path('infra/runtime/rechunk-v1');out.mkdir(exist_ok=True)
(out/'source.jsonl').write_text(body,encoding='utf-8')
(out/'source-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'chunks':manifest['chunk_count'],'documents':[{'id':r['ma_tai_lieu'],'keys':list(r['noi_dung']),'item0':r['noi_dung']['muc'][0]} for r in docs]},ensure_ascii=False))
for path in Path('infra/runtime/admin-documents').glob('*/parsed/document.json'):
    data=json.loads(path.read_text(encoding='utf-8'))
    if data.get('pdf_sha256') or data.get('sha256'): print(path, data.get('pdf_sha256',data.get('sha256')))
    print(json.dumps({'path':str(path),'keys':list(data),'labels':dict(collections.Counter(b['label'] for b in data.get('blocks',[]))),
        'scc_blocks':[b for b in data.get('blocks',[]) if 'UNG THƯ BIỂU MÔ TẾ BÀO VẢY'==b['text'].strip()]},ensure_ascii=False))
