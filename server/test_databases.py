"""Optional real services tests, isolated synthetic data; no SQLite substitutes."""
import asyncio
import base64
import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
import httpx
import psycopg
from psycopg.conninfo import make_conninfo
import pytest
from fastapi.testclient import TestClient
from app import create_app, Knowledge
from journal_store import PostgresJournal
from vector_store import QdrantKnowledge
from schema_tieng_viet import chuyen_doi_ten
from kb_store import luu_ban_thao, ROOT
from admin_store import AdminStore
from schema_migrations import migrate
from test_app import CHUNK, FakeLM

@pytest.mark.skipif(os.environ.get('RUN_DATABASE_TESTS')!='1',reason='Requires real PostgreSQL')
def test_parallel_schema_initialization_is_serialized_and_migrations_are_immutable(monkeypatch):
    schema='kiem_thu_startup_'+uuid4().hex
    with psycopg.connect(os.environ['DATABASE_URL'],autocommit=True) as connection:
        connection.execute(psycopg.sql.SQL('CREATE SCHEMA {}').format(psycopg.sql.Identifier(schema)))
    dsn=make_conninfo(os.environ['DATABASE_URL'],options=f'-csearch_path={schema}')
    barrier=Barrier(2)
    def initialize():
        barrier.wait(timeout=10)
        AdminStore(dsn).initialize()
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda _:initialize(),range(2)))
        with psycopg.connect(dsn) as connection:
            count=connection.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema=current_schema()").fetchone()[0]
            assert count >= 15
            versions=connection.execute('SELECT ma_phien_ban,ma_bam FROM phien_ban_migration ORDER BY ma_phien_ban').fetchall()
            assert [row[0] for row in versions]==['0001_journal_tieng_viet','0002_journal_tables','0003_kho_kien_thuc','0004_quan_tri_tai_lieu','0005_journal_rename_guard','0006_source_reuse_rights_gate']
            assert all(len(row[1].strip())==64 for row in versions)
        original_schema_file=__import__('schema_migrations')._schema_file
        def altered_schema_file(relative):
            content,apply=original_schema_file(relative)
            return (content+'\n-- immutable migration tamper fixture\n',apply) if relative=='kb/schema.sql' else (content,apply)
        monkeypatch.setattr('schema_migrations._schema_file',altered_schema_file)
        with psycopg.connect(dsn) as connection:
            with pytest.raises(RuntimeError,match='changed after application'):
                __import__('schema_migrations').migrate(connection)
    finally:
        with psycopg.connect(os.environ['DATABASE_URL'],autocommit=True) as connection:
            connection.execute(psycopg.sql.SQL('DROP SCHEMA {} CASCADE').format(psycopg.sql.Identifier(schema)))

@pytest.mark.skipif(os.environ.get('RUN_DATABASE_TESTS')!='1',reason='Requires real PostgreSQL')
def test_schema_migrations_upgrade_legacy_database_and_preserve_journal_data():
    schema='kiem_thu_migration_'+uuid4().hex
    dsn=os.environ['DATABASE_URL']
    with psycopg.connect(dsn,autocommit=True) as connection:
        connection.execute(psycopg.sql.SQL('CREATE SCHEMA {}').format(psycopg.sql.Identifier(schema)))
    scoped=make_conninfo(dsn,options=f'-csearch_path={schema}')
    identifier=uuid4();owner='d'*64;ciphertext=os.urandom(52)
    try:
        with psycopg.connect(scoped) as connection:
            connection.execute('CREATE TABLE journal_owners(token_hash CHAR(64) PRIMARY KEY,created_at TIMESTAMPTZ NOT NULL DEFAULT now())')
            connection.execute('CREATE TABLE journal_observations(owner_hash CHAR(64) REFERENCES journal_owners(token_hash),id UUID NOT NULL,ciphertext BYTEA NOT NULL,PRIMARY KEY(owner_hash,id))')
            connection.execute('INSERT INTO journal_owners(token_hash) VALUES (%s)',(owner,))
            connection.execute('INSERT INTO journal_observations VALUES (%s,%s,%s)',(owner,identifier,ciphertext))
            migrate(connection)
            assert connection.execute('SELECT ma_thiet_bi,ma_ghi_nhan,du_lieu_ma_hoa FROM lan_ghi_nhan').fetchone()==(owner,identifier,ciphertext)
            assert connection.execute('SELECT count(*) FROM phien_ban_migration').fetchone()[0]==6
            assert connection.execute("SELECT to_regclass('journal_owners'),to_regclass('journal_observations')").fetchone()==(None,None)
    finally:
        with psycopg.connect(dsn,autocommit=True) as connection:
            connection.execute(psycopg.sql.SQL('DROP SCHEMA {} CASCADE').format(psycopg.sql.Identifier(schema)))

@pytest.mark.skipif(os.environ.get('RUN_DATABASE_TESTS')!='1',reason='Real PostgreSQL not requested')
def test_kb_draft_import_is_repeatable_and_preserves_review_gates():
    schema='kiem_thu_kb_'+uuid4().hex
    with psycopg.connect(os.environ['DATABASE_URL']) as connection:
        try:
            connection.execute(psycopg.sql.SQL('CREATE SCHEMA {}').format(psycopg.sql.Identifier(schema)))
            connection.execute(psycopg.sql.SQL('SET LOCAL search_path TO {}').format(psycopg.sql.Identifier(schema)))
            first=luu_ban_thao(connection,ROOT/'kb/ban_thao')
            assert luu_ban_thao(connection,ROOT/'kb/ban_thao')==first
            assert connection.execute('SELECT count(*) FROM tai_lieu').fetchone()[0]==31
            assert connection.execute('SELECT count(*) FROM doan_kien_thuc WHERE da_duyet').fetchone()[0]==0
            with pytest.raises(psycopg.errors.CheckViolation):
                with connection.transaction():connection.execute('UPDATE doan_kien_thuc SET da_duyet=TRUE')
            with pytest.raises(psycopg.errors.CheckViolation):
                with connection.transaction():connection.execute('UPDATE phien_ban_kho_kien_thuc SET da_kiem_tra=TRUE')
        finally:connection.rollback()

@pytest.mark.skipif(os.environ.get('RUN_DATABASE_TESTS')!='1',reason='Real PostgreSQL not requested')
def test_vietnamese_schema_migration_preserves_data_and_foreign_key():
    schema='kiem_thu_'+uuid4().hex
    owner='a'*64;identifier=uuid4();raw=os.urandom(100)
    with psycopg.connect(os.environ['DATABASE_URL']) as connection:
        try:
            connection.execute(psycopg.sql.SQL('CREATE SCHEMA {}').format(psycopg.sql.Identifier(schema)))
            connection.execute(psycopg.sql.SQL('SET LOCAL search_path TO {}').format(psycopg.sql.Identifier(schema)))
            connection.execute('CREATE TABLE journal_owners (token_hash CHAR(64) PRIMARY KEY, created_at TIMESTAMPTZ NOT NULL DEFAULT now())')
            connection.execute('CREATE TABLE journal_observations (owner_hash CHAR(64) REFERENCES journal_owners(token_hash), id UUID NOT NULL, ciphertext BYTEA NOT NULL, PRIMARY KEY(owner_hash,id))')
            connection.execute('INSERT INTO journal_owners(token_hash) VALUES (%s)',(owner,))
            connection.execute('INSERT INTO journal_observations VALUES (%s,%s,%s)',(owner,identifier,raw))
            before=connection.execute('SELECT token_hash,created_at FROM journal_owners').fetchone()
            chuyen_doi_ten(connection);chuyen_doi_ten(connection)
            assert connection.execute('SELECT ma_thiet_bi,ngay_tao FROM thiet_bi').fetchone()==before
            assert connection.execute('SELECT ma_thiet_bi,ma_ghi_nhan,du_lieu_ma_hoa FROM lan_ghi_nhan').fetchone()==(owner,identifier,raw)
            assert connection.execute("SELECT to_regclass('journal_owners'),to_regclass('journal_observations')").fetchone()==(None,None)
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                with connection.transaction():
                    connection.execute('INSERT INTO lan_ghi_nhan VALUES (%s,%s,%s)',('b'*64,uuid4(),raw))
        finally:
            # Roll back the entire isolated schema and fixtures.
            connection.rollback()

@pytest.mark.skipif(os.environ.get('RUN_DATABASE_TESTS')!='1',reason='Set RUN_DATABASE_TESTS=1 with real PostgreSQL/Qdrant running')
def test_postgres_owner_isolation_and_ciphertext_roundtrip():
    store=PostgresJournal(os.environ['DATABASE_URL']);store.initialize()
    api=TestClient(create_app(Knowledge([], 'fixture',False,None),FakeLM(),journal=store))
    first=uuid4().hex+uuid4().hex;second=uuid4().hex+uuid4().hex
    headers={'Authorization':'Bearer '+first};other={'Authorization':'Bearer '+second}
    identifier=str(uuid4());identifier2=str(uuid4());raw=b'\x0c'+os.urandom(100);raw2=b'\x0c'+os.urandom(100)
    item={'id':identifier,'payload':base64.b64encode(raw).decode()}
    item2={'id':identifier2,'payload':base64.b64encode(raw2).decode()}
    try:
        unauthorized=api.get('/api/journal')
        assert unauthorized.status_code==401
        assert unauthorized.json()['error']['code']=='unauthorized'
        assert api.post('/api/journal',json=item,headers=headers).status_code==200
        duplicate=api.post('/api/journal',json=item,headers=headers)
        assert duplicate.status_code==409 and duplicate.json()['error']['code']=='conflict'
        assert api.post('/api/journal',json=item2,headers=headers).status_code==200
        assert api.get('/api/journal',headers=other).json()['items']==[]
        assert api.post('/api/journal/delete',headers=other,json={'ids':[identifier]}).status_code==200
        assert {row['id'] for row in api.get('/api/journal',headers=headers).json()['items']}=={identifier,identifier2}
        owner=hashlib.sha256(first.encode()).hexdigest()
        with psycopg.connect(store.dsn) as connection:
            stored=connection.execute('SELECT du_lieu_ma_hoa FROM lan_ghi_nhan WHERE ma_thiet_bi=%s AND ma_ghi_nhan=%s',(owner,identifier)).fetchone()[0]
            assert bytes(stored)==raw
        assert api.post('/api/journal/delete',json={'ids':[identifier]},headers=headers).status_code==200
        remaining=api.get('/api/journal',headers=headers).json()['items']
        assert [row['id'] for row in remaining]==[identifier2]
        with psycopg.connect(store.dsn) as connection:
            assert connection.execute('SELECT count(*) FROM lan_ghi_nhan WHERE ma_thiet_bi=%s',(owner,)).fetchone()[0]==1
        assert api.delete('/api/journal',headers=headers).status_code==200
        assert api.get('/api/journal',headers=headers).json()['items']==[]
        with psycopg.connect(store.dsn) as connection:
            assert connection.execute('SELECT count(*) FROM lan_ghi_nhan WHERE ma_thiet_bi=%s',(owner,)).fetchone()[0]==0
    finally:
        store.delete(hashlib.sha256(first.encode()).hexdigest())
        with psycopg.connect(store.dsn) as connection:
            connection.execute('DELETE FROM thiet_bi WHERE ma_thiet_bi=%s',(hashlib.sha256(first.encode()).hexdigest(),))

@pytest.mark.skipif(os.environ.get('RUN_DATABASE_TESTS')!='1',reason='Set RUN_DATABASE_TESTS=1 with real PostgreSQL running')
def test_parallel_journal_writes_cannot_exceed_device_quota():
    store=PostgresJournal(os.environ['DATABASE_URL']);store.initialize()
    token=uuid4().hex+uuid4().hex
    owner=hashlib.sha256(token.encode()).hexdigest()
    api=TestClient(create_app(Knowledge([], 'fixture',False,None),FakeLM(),journal=store))
    headers={'Authorization':'Bearer '+token}
    try:
        with psycopg.connect(store.dsn) as connection:
            connection.execute('INSERT INTO thiet_bi(ma_thiet_bi) VALUES (%s)',(owner,))
            connection.cursor().executemany(
                'INSERT INTO lan_ghi_nhan(ma_thiet_bi,ma_ghi_nhan,du_lieu_ma_hoa) VALUES (%s,%s,%s)',
                [(owner,uuid4(),b'\x0c'+os.urandom(50)) for _ in range(249)],
            )

        barrier=Barrier(2)
        def insert_one():
            barrier.wait(timeout=5)
            return api.post('/api/journal',headers=headers,json={
                'id':str(uuid4()),
                'payload':base64.b64encode(b'\x0c'+os.urandom(50)).decode(),
            }).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses=list(pool.map(lambda _:insert_one(),range(2)))
        assert sorted(statuses)==[200,409]
        with psycopg.connect(store.dsn) as connection:
            count=connection.execute('SELECT count(*) FROM lan_ghi_nhan WHERE ma_thiet_bi=%s',(owner,)).fetchone()[0]
            assert count==250
    finally:
        store.delete(owner)
        with psycopg.connect(store.dsn) as connection:
            connection.execute('DELETE FROM thiet_bi WHERE ma_thiet_bi=%s',(owner,))

@pytest.mark.skipif(os.environ.get('RUN_DATABASE_TESTS')!='1',reason='Real Qdrant not requested')
def test_qdrant_index_query_and_canonical_source_filter():
    async def run():
        kb=Knowledge([CHUNK],'fixture-'+uuid4().hex,True,.01,'engineering-fixture',4)
        class FixtureVectors(QdrantKnowledge):
            async def vector_batch(self,texts,client=None):return [[1.,0.,0.,0.] for _ in texts]
        vector=FixtureVectors(kb);vector.collection='engineering_'+uuid4().hex;vector.dim=4;vector.model='engineering-fixture'
        try:
            await vector.index()
            results=await vector.retrieve('Nhật ký thử nghiệm')
            assert [c.id for c in results]==[CHUNK.id]
            kb.validated=False
            assert await vector.retrieve('Nhật ký')==[]
        finally:
            async with httpx.AsyncClient(headers=vector.headers) as client:
                await client.delete(vector.url+'/collections/'+vector.collection)
    asyncio.run(run())
