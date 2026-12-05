"""Switch only the explicit unpublished report preview after engineering checks."""
import json,asyncio,unicodedata
from pathlib import Path
import httpx,os
import app
from report_rag import CONFIG
from structured_report import FOLDER,snapshot
from kb_release import build_candidate
from admin_store import AdminStore

async def main():
    config=json.loads((FOLDER/'report-config.json').read_text(encoding='utf-8'))
    comparison=json.loads(Path('experiments/structured-comparison.json').read_text(encoding='utf-8'))
    if not config['ready'] or config['indexed']!=config['total'] or config['qa_validated'] or comparison['new_hash']!=config['kb_hash']:
        raise ValueError('Candidate/index/comparison mismatch')
    if len(comparison['questions'])<6 or any(r['structured']['status']!='answered' or not r['structured']['citations'] for r in comparison['questions']):
        raise ValueError('Engineering regression incomplete')
    with AdminStore(os.environ['DATABASE_URL']).connect() as db:body,manifest=build_candidate(db,config['version'])
    kb,r=snapshot(config,body,manifest)
    async with httpx.AsyncClient(timeout=30,headers=r.headers) as client:
        response=await client.post(f'{r.url}/collections/{r.collection}/points/count',json={'exact':True});response.raise_for_status()
        if response.json()['result']['count']!=len(kb.chunks):raise ValueError('Qdrant count mismatch')
    backup=CONFIG.with_name('report-rag-before-structured.json')
    if not backup.exists():backup.write_bytes(CONFIG.read_bytes())
    temp=CONFIG.with_suffix('.tmp');temp.write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(CONFIG)
    print(json.dumps({'report_chunks':len(kb.chunks),'collection':r.collection,'qa_validated':False,'rollback':str(backup)}))
if __name__=='__main__':asyncio.run(main())
