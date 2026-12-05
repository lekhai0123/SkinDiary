"""Restore a local backup into disposable PostgreSQL/Qdrant test targets."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import httpx
from dotenv import load_dotenv

from backup_local import INFRA, PG_BIN, ROOT, postgres_config, sha256

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

EXPECTED_TABLES = {
    'phien_ban_migration', 'thiet_bi', 'lan_ghi_nhan',
    'benh', 'nguon_tham_khao', 'phien_ban_kho_kien_thuc', 'tai_lieu', 'doan_kien_thuc',
    'quan_tri_vien', 'phien_quan_tri', 'tac_vu_nhap_tai_lieu', 'chinh_sua_doan_nhap',
    'quyet_dinh_trang_nhap', 'tac_vu_phuc_hoi_trang', 'lua_chon_doan_nhap',
    'nhat_ky_quan_tri', 'kiem_dinh_kien_thuc', 'kho_kien_thuc_dang_dung',
    'ban_phat_hanh_kien_thuc', 'tai_lieu_trong_ban_phat_hanh', 'bo_cau_hoi_nhap',
    'xac_nhan_quyen_tai_lieu',
}
EXPECTED_MIGRATION_COUNT = 6
MIN_EXPECTED_CONSTRAINTS = 212


def verify(backup_directory, *, postgres_only=False):
    load_dotenv(ROOT/'.env')
    folder=Path(backup_directory).resolve()
    marker=folder/'INCOMPLETE.txt'
    if marker.exists():raise ValueError('Backup is marked incomplete.')
    manifest=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('format_version')!=1:raise ValueError('Unsupported backup manifest version.')
    dump=(folder/manifest['postgres']['dump_file']).resolve()
    if folder not in dump.parents or not dump.is_file() or sha256(dump)!=manifest['postgres']['dump_sha256']:
        raise ValueError('PostgreSQL dump path or hash is invalid.')
    if not postgres_only:
        full_snapshot=(folder/manifest['qdrant']['full_snapshot_file']).resolve()
        if folder not in full_snapshot.parents or not full_snapshot.is_file() or sha256(full_snapshot)!=manifest['qdrant']['full_snapshot_sha256']:
            raise ValueError('Full Qdrant snapshot path or hash is invalid.')
        for item in manifest['qdrant']['collections']:
            snapshot=(folder/item['file']).resolve()
            if folder not in snapshot.parents or not snapshot.is_file() or sha256(snapshot)!=item['sha256']:
                raise ValueError('Collection snapshot path or hash is invalid.')
    cfg=postgres_config(os.environ['DATABASE_URL'])
    if cfg['database']!=manifest['postgres']['database'] or cfg['host']!=manifest['postgres']['host'] or cfg['port']!=str(manifest['postgres']['port']):
        raise ValueError('The backup belongs to a different PostgreSQL target.')
    verify_db='kiem_tra_phuc_hoi_'+uuid4().hex[:12]
    db_env=os.environ.copy();db_env['PGPASSWORD']=cfg['password']
    created=False;restored_collections=[]
    qdrant_url=None;qdrant_key=None
    if not postgres_only:
        qdrant_url=os.environ['QDRANT_URL'].rstrip('/')
        qdrant_key=os.environ['QDRANT_API_KEY']
        if qdrant_url!=manifest['qdrant']['url']:raise ValueError('The backup belongs to a different Qdrant endpoint.')
    try:
        subprocess.run([str(PG_BIN/'createdb.exe'),'--host',cfg['host'],'--port',cfg['port'],
            '--username',cfg['user'],'--template', 'template0','--encoding','UTF8','--owner',cfg['user'],verify_db],
            env=db_env,capture_output=True,text=True,check=True,timeout=60)
        created=True
        subprocess.run([str(PG_BIN/'pg_restore.exe'),'--exit-on-error','--single-transaction','--no-owner','--no-acl',
            '--host',cfg['host'],'--port',cfg['port'],'--username',cfg['user'],'--dbname',verify_db,str(dump)],
            env=db_env,capture_output=True,text=True,check=True,timeout=600)
        import psycopg
        from schema_migrations import migrate
        with psycopg.connect(host=cfg['host'],port=cfg['port'],user=cfg['user'],password=cfg['password'],dbname=verify_db,connect_timeout=5) as db:
            # Exercise the deployed startup path against the complete restored
            # database. Existing migration hashes must match and initialization
            # must be idempotent before this backup is considered recoverable.
            migrate(db)
            active=db.execute("SELECT ma_phien_ban,ten_collection,lan_cap_nhat FROM kho_kien_thuc_dang_dung WHERE ma_kho='chinh'").fetchone()
            migration_count=db.execute('SELECT count(*) FROM phien_ban_migration').fetchone()[0]
            restored_tables={row[0] for row in db.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'").fetchall()}
            missing_tables=EXPECTED_TABLES-restored_tables
            if missing_tables:raise RuntimeError('Restored PostgreSQL is missing required application tables.')
            constraint_count=db.execute("SELECT count(*) FROM information_schema.table_constraints WHERE constraint_schema='public'").fetchone()[0]
            if constraint_count < MIN_EXPECTED_CONSTRAINTS:raise RuntimeError('Restored PostgreSQL is missing required application constraints.')
            if migration_count < EXPECTED_MIGRATION_COUNT:raise RuntimeError('Restored PostgreSQL did not apply all current migrations.')
        expected=manifest['active_kb']
        if not active or tuple(active)!=(expected['version'],expected['collection'],expected['activation_generation']):
            raise RuntimeError('Restored PostgreSQL active KB pointer does not match the backup manifest.')
        if migration_count<1:raise RuntimeError('Restored database is missing its migration ledger.')

        if not postgres_only:
            with httpx.Client(headers={'api-key':qdrant_key},timeout=httpx.Timeout(600,connect=5)) as client:
                for index,item in enumerate(manifest['qdrant']['collections']):
                    target=f'backup_verify_{uuid4().hex[:8]}_{index}'
                    snapshot=folder/item['file']
                    with snapshot.open('rb') as stream:
                        response=client.post(f'{qdrant_url}/collections/{target}/snapshots/upload',
                            params={'priority':'snapshot'},files={'snapshot':(item['snapshot_name'],stream,'application/octet-stream')})
                    response.raise_for_status();restored_collections.append(target)
                    info=client.get(f'{qdrant_url}/collections/{target}');info.raise_for_status()
                    count=info.json()['result'].get('points_count',0)
                    if count!=item['points_count']:
                        raise RuntimeError(f'Restored Qdrant point count mismatch for collection #{index}.')
    finally:
        cleanup_errors=[]
        if restored_collections:
            with httpx.Client(headers={'api-key':qdrant_key},timeout=30) as client:
                for name in restored_collections:
                    response=client.delete(f'{qdrant_url}/collections/{name}')
                    if response.status_code not in (200,404):cleanup_errors.append('Qdrant temporary collection cleanup failed.')
        if created:
            result=subprocess.run([str(PG_BIN/'dropdb.exe'),'--if-exists','--host',cfg['host'],'--port',cfg['port'],
                '--username',cfg['user'],verify_db],env=db_env,capture_output=True,text=True,timeout=60)
            if result.returncode:cleanup_errors.append('Temporary PostgreSQL database cleanup failed.')
        if cleanup_errors:raise RuntimeError(' '.join(cleanup_errors))
    return {'verified':True,'postgres_restore':True,'postgres_migrations_idempotent':True,
            'postgres_required_tables':len(EXPECTED_TABLES),'postgres_constraints':constraint_count,
            'postgres_migrations':migration_count,
            'qdrant_restored_collections':len(restored_collections),
            'qdrant_points':0 if postgres_only else sum(item['points_count'] for item in manifest['qdrant']['collections']),
            'qdrant_skipped':postgres_only,
            'production_collections_modified':False}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Verify a local backup using disposable targets; --postgres-only skips all Qdrant snapshots.')
    parser.add_argument('backup_directory',type=Path)
    parser.add_argument('--postgres-only',action='store_true',help='Restore and migrate only the PostgreSQL dump; do not read or restore Qdrant snapshots.')
    args=parser.parse_args()
    try:print(json.dumps(verify(args.backup_directory,postgres_only=args.postgres_only),ensure_ascii=False))
    except Exception as exc:
        print(f'Restore verification failed ({type(exc).__name__}); temporary targets are cleaned when possible.',flush=True)
        raise SystemExit(1)
