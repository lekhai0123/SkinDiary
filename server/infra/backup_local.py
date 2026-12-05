"""Create a consistency-checked local PostgreSQL + Qdrant backup."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import unquote, urlsplit
from uuid import uuid4

import httpx
import psycopg
from dotenv import load_dotenv

ROOT=Path(__file__).resolve().parents[1]
INFRA=ROOT/'infra'
PG_BIN=INFRA/'runtime/postgres/pgsql/bin'
DEFAULT_BACKUP_ROOT=INFRA/'backups'


def sha256(path):
    digest=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):digest.update(block)
    return digest.hexdigest()


def postgres_config(dsn):
    parsed=urlsplit(dsn)
    if parsed.scheme not in ('postgres','postgresql') or parsed.hostname not in ('127.0.0.1','localhost','::1'):
        raise ValueError('Backup script accepts only the configured local PostgreSQL service.')
    if not parsed.username or parsed.password is None or not parsed.path.strip('/'):
        raise ValueError('DATABASE_URL is incomplete.')
    return {'host':parsed.hostname,'port':str(parsed.port or 5432),'user':unquote(parsed.username),
            'password':unquote(parsed.password),'database':unquote(parsed.path.strip('/'))}


def database_state(dsn):
    with psycopg.connect(dsn,connect_timeout=5) as db:
        active=db.execute("SELECT ma_phien_ban,ten_collection,lan_cap_nhat FROM kho_kien_thuc_dang_dung WHERE ma_kho='chinh'").fetchone()
        jobs=db.execute("SELECT count(*) FROM tac_vu_nhap_tai_lieu WHERE trang_thai IN ('cho_xu_ly','dang_xu_ly')").fetchone()[0]
        qa=db.execute("SELECT count(*) FROM bo_cau_hoi_nhap WHERE trang_thai='dang_tao'").fetchone()[0]
        size=db.execute('SELECT pg_database_size(current_database())').fetchone()[0]
    if not active:raise RuntimeError('Active KB pointer row is missing; refusing a cross-store backup.')
    if jobs or qa:raise RuntimeError('An ingestion or QA task is running; wait before taking a consistent backup.')
    return {'active_version':active[0],'active_collection':active[1],
            'activation_generation':active[2],'postgres_bytes':size}


def qdrant_state(client,base):
    response=client.get(base+'/collections');response.raise_for_status()
    names=sorted(item['name'] for item in response.json()['result']['collections'])
    collections=[]
    for name in names:
        response=client.get(f'{base}/collections/{name}');response.raise_for_status()
        result=response.json()['result']
        collections.append({'name':name,'status':result['status'],'points_count':result.get('points_count',0),
                            'indexed_vectors_count':result.get('indexed_vectors_count',0)})
    return collections


def snapshot_download(client,url,destination):
    response=client.post(url);response.raise_for_status()
    result=response.json().get('result')
    name=result.get('name') if isinstance(result,dict) else None
    if not name or '/' in name or '\\' in name:raise RuntimeError('Qdrant returned an invalid snapshot name.')
    with client.stream('GET',url+'/'+name) as download:
        download.raise_for_status()
        with destination.open('wb') as stream:
            for block in download.iter_bytes(1024*1024):
                if block:stream.write(block)
    if not destination.is_file() or destination.stat().st_size==0:raise RuntimeError('Qdrant snapshot download is empty.')
    return name


def create_backup(output_root=DEFAULT_BACKUP_ROOT):
    load_dotenv(ROOT/'.env')
    cfg=postgres_config(os.environ['DATABASE_URL'])
    qdrant_url=os.environ['QDRANT_URL'].rstrip('/')
    qdrant_key=os.environ['QDRANT_API_KEY']
    qdrant_host=urlsplit(qdrant_url).hostname
    if qdrant_host not in ('127.0.0.1','localhost','::1'):
        raise ValueError('Backup script accepts only the configured local Qdrant service.')
    output_root=Path(output_root).resolve()
    output_root.mkdir(parents=True,exist_ok=True)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    folder=output_root/f'{stamp}-{uuid4().hex[:8]}'
    folder.mkdir()
    marker=folder/'INCOMPLETE.txt'
    marker.write_text('Backup incomplete. Do not use for restore.\n',encoding='utf-8')
    try:
        before_db=database_state(os.environ['DATABASE_URL'])
        snapshot_root=folder/'qdrant';snapshot_root.mkdir()
        with httpx.Client(headers={'api-key':qdrant_key},timeout=httpx.Timeout(600,connect=5)) as client:
            before_qdrant=qdrant_state(client,qdrant_url)
            full_name=snapshot_download(client,qdrant_url+'/snapshots',snapshot_root/'qdrant-full.snapshot')
            collection_items=[]
            for index,item in enumerate(before_qdrant):
                safe_name=f'collection-{index:03d}.snapshot'
                path=snapshot_root/safe_name
                name=snapshot_download(client,f"{qdrant_url}/collections/{item['name']}/snapshots",path)
                collection_items.append({**item,'snapshot_name':name,'file':f'qdrant/{safe_name}','sha256':sha256(path),'bytes':path.stat().st_size})

        db_env=os.environ.copy();db_env['PGPASSWORD']=cfg['password']
        dump=folder/'postgres.dump'
        args=[str(PG_BIN/'pg_dump.exe'),'--format=custom','--no-acl',
              '--host',cfg['host'],'--port',cfg['port'],'--username',cfg['user'],
              '--dbname',cfg['database'],'--file',str(dump)]
        process=subprocess.run(args,env=db_env,capture_output=True,text=True,timeout=600)
        if process.returncode:raise RuntimeError('pg_dump failed; check PostgreSQL service and local logs.')
        if not dump.is_file() or dump.stat().st_size==0:raise RuntimeError('pg_dump created an empty backup.')
        with httpx.Client(headers={'api-key':qdrant_key},timeout=httpx.Timeout(600,connect=5)) as client:
            after_qdrant=qdrant_state(client,qdrant_url)
        after_db=database_state(os.environ['DATABASE_URL'])
        if before_db['active_version']!=after_db['active_version'] or before_db['active_collection']!=after_db['active_collection'] or before_db['activation_generation']!=after_db['activation_generation']:
            raise RuntimeError('The active KB changed during backup; discard this incomplete snapshot and retry.')
        if before_qdrant!=after_qdrant:
            raise RuntimeError('Qdrant collections changed during backup; discard this incomplete snapshot and retry.')

        manifest={'format_version':1,'created_utc':datetime.now(timezone.utc).isoformat(),
            'postgres':{'host':cfg['host'],'port':int(cfg['port']),'database':cfg['database'],
                        'dump_file':'postgres.dump','dump_sha256':sha256(dump),'dump_bytes':dump.stat().st_size,
                        'database_bytes':before_db['postgres_bytes']},
            'active_kb':{'version':before_db['active_version'],'collection':before_db['active_collection'],
                         'activation_generation':before_db['activation_generation']},
            'qdrant':{'url':qdrant_url,'full_snapshot_name':full_name,'full_snapshot_file':'qdrant/qdrant-full.snapshot',
                      'full_snapshot_sha256':sha256(snapshot_root/'qdrant-full.snapshot'),
                      'collections':collection_items}}
        (folder/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        marker.unlink()
        return {'backup_directory':str(folder),'postgres_bytes':dump.stat().st_size,
                'qdrant_full_snapshot_bytes':(snapshot_root/'qdrant-full.snapshot').stat().st_size,
                'qdrant_collections':len(collection_items),'complete':True}
    except Exception as exc:
        marker.write_text('Backup incomplete: '+type(exc).__name__+'\n',encoding='utf-8')
        raise


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Back up local PostgreSQL and Qdrant; refuses active ingestion/QA or KB activation changes.')
    parser.add_argument('--output-root',type=Path,default=DEFAULT_BACKUP_ROOT)
    args=parser.parse_args()
    try:print(json.dumps(create_backup(args.output_root),ensure_ascii=False))
    except Exception as exc:
        print(f'Backup failed ({type(exc).__name__}). Check local service health; partial output is marked INCOMPLETE.',file=sys.stderr)
        raise SystemExit(1)
