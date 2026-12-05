"""Resumable isolated Qdrant index. Does not switch the live report pointer."""
import asyncio,json,hashlib
from uuid import uuid5,NAMESPACE_URL
from pathlib import Path
import httpx
import app
from structured_report import FOLDER,snapshot
from report_rag import CONFIG
from kb_release import build_candidate
from admin_store import AdminStore
import os

async def main():
    old=json.loads(CONFIG.read_text(encoding='utf-8'));manifest=json.loads((FOLDER/'manifest.json').read_text(encoding='utf-8'))
    config=old|{'chunking':manifest['chunking'],'source_kb_hash':manifest['source_kb_hash'],'kb_hash':manifest['kb_sha256'],
        'collection':'bao_cao_struct_'+manifest['kb_sha256'][:20],'ready':False,'indexed':0,'total':manifest['chunk_count'],'qa_validated':False}
    with AdminStore(os.environ['DATABASE_URL']).connect() as db:body,source_manifest=build_candidate(db,config['version'])
    kb,r=snapshot(config,body,source_manifest);await r.ensure_collection()
    previous=FOLDER/'previous-report-config.json'
    reuse=json.loads(previous.read_text(encoding='utf-8')) if previous.exists() else {}
    reuse_collection=reuse.get('collection') if reuse.get('ready') and reuse.get('source_kb_hash')==config['source_kb_hash'] else None
    def write():
        tmp=(FOLDER/'report-config.tmp');tmp.write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(FOLDER/'report-config.json')
    write()
    async with httpx.AsyncClient(timeout=180,headers=r.headers) as client:
        for offset in range(0,len(kb.chunks),2):
            batch=kb.chunks[offset:offset+2];ids=[str(uuid5(NAMESPACE_URL,kb.version+':'+c.id)) for c in batch]
            existing=await client.post(f'{r.url}/collections/{r.collection}/points',json={'ids':ids,'with_payload':False,'with_vector':False});existing.raise_for_status()
            found={p['id'] for p in existing.json()['result']};missing=[(c,i) for c,i in zip(batch,ids) if i not in found]
            if missing:
                reused={}
                if reuse_collection:
                    cached=await client.post(f'{r.url}/collections/{reuse_collection}/points',json={'ids':[i for _,i in missing],'with_payload':True,'with_vector':True});cached.raise_for_status()
                    for p in cached.json()['result']:
                        for c,i in missing:
                            if p['id']==i and p['payload'].get('text')==c.text and p['payload'].get('title')==c.title and p['payload'].get('kb_version')==kb.version and len(p['vector'])==1024:
                                reused[i]=p['vector']
                fresh=[(c,i) for c,i in missing if i not in reused]
                vectors=[]
                if fresh:
                    response=await client.post(r.embedding_url+'/embeddings',json={'model':r.model,'input':[c.title+'\n'+c.text for c,_ in fresh]});response.raise_for_status()
                    vectors=response.json()['data']
                    if len(vectors)!=len(fresh) or any(v['index']!=i or len(v['embedding'])!=1024 for i,v in enumerate(vectors)):raise ValueError('Embedding contract mismatch')
                vector_map=reused|{i:v['embedding'] for (_,i),v in zip(fresh,vectors)}
                points=[{'id':i,'vector':vector_map[i],'payload':c.model_dump(mode='json')|{'kb_version':kb.version}} for c,i in missing]
                response=await client.put(f'{r.url}/collections/{r.collection}/points?wait=true',json={'points':points});response.raise_for_status()
            config['indexed']=min(offset+2,len(kb.chunks));write()
            if offset%100==0:print(f"Indexed {config['indexed']}/{config['total']}",flush=True)
    with AdminStore(os.environ['DATABASE_URL']).connect() as db:_,fresh=build_candidate(db,config['version'])
    if fresh['kb_sha256']!=config['source_kb_hash']:raise ValueError('Source changed during indexing')
    config['ready']=True;write();print('Isolated structured collection ready; live pointer unchanged.',flush=True)
if __name__=='__main__':asyncio.run(main())
