"""Transactional, hash-checked PostgreSQL schema migrations."""
import hashlib
import inspect
from pathlib import Path

import psycopg

ROOT=Path(__file__).resolve().parent
MIGRATION_LOCK=54329003


def _hash(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def _row_value(row,key,index):
    return row[key] if isinstance(row,dict) else row[index]


def _apply_legacy_names(connection):
    from schema_tieng_viet import chuyen_doi_ten
    chuyen_doi_ten(connection)


def _legacy_migration_hash():
    from schema_tieng_viet import chuyen_doi_ten
    return _hash(inspect.getsource(_apply_legacy_names)+inspect.getsource(chuyen_doi_ten))


def _apply_journal_tables(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS thiet_bi (
        ma_thiet_bi CHAR(64) CONSTRAINT khoa_chinh_thiet_bi PRIMARY KEY,
        ngay_tao TIMESTAMPTZ NOT NULL DEFAULT now())''')
    connection.execute('''CREATE TABLE IF NOT EXISTS lan_ghi_nhan (
        ma_thiet_bi CHAR(64) NOT NULL CONSTRAINT khoa_ngoai_thiet_bi REFERENCES thiet_bi(ma_thiet_bi),
        ma_ghi_nhan UUID NOT NULL,
        du_lieu_ma_hoa BYTEA NOT NULL,
        CONSTRAINT khoa_chinh_lan_ghi_nhan PRIMARY KEY(ma_thiet_bi,ma_ghi_nhan))''')


def _schema_file(relative):
    content=(ROOT/relative).read_text(encoding='utf-8')
    def apply(connection):
        connection.execute(content)
    return content,apply


def migrate(connection):
    """Apply immutable migrations once, under one transaction/advisory lock.

    Existing installations without a ledger are upgraded by the idempotent
    baseline SQL. Future schema changes must add a new migration step; changing
    a step already recorded is rejected by its content hash.
    """
    connection.execute('SELECT pg_advisory_xact_lock(%s)',(MIGRATION_LOCK,))
    connection.execute('''CREATE TABLE IF NOT EXISTS phien_ban_migration (
        ma_phien_ban TEXT PRIMARY KEY,
        ma_bam CHAR(64) NOT NULL,
        ngay_ap_dung TIMESTAMPTZ NOT NULL DEFAULT now())''')
    recorded={_row_value(row,'ma_phien_ban',0):_row_value(row,'ma_bam',1)
              for row in connection.execute('SELECT ma_phien_ban,ma_bam FROM phien_ban_migration').fetchall()}
    kb_sql,kb_apply=_schema_file('kb/schema.sql')
    admin_sql,admin_apply=_schema_file('admin/schema.sql')
    rights_sql,rights_apply=_schema_file('admin/rights.sql')
    steps=[
        ('0001_journal_tieng_viet',_hash(inspect.getsource(_apply_legacy_names)),_apply_legacy_names),
        ('0002_journal_tables',_hash(inspect.getsource(_apply_journal_tables)),_apply_journal_tables),
        ('0003_kho_kien_thuc',_hash(kb_sql),kb_apply),
        ('0004_quan_tri_tai_lieu',_hash(admin_sql),admin_apply),
        ('0005_journal_rename_guard',_legacy_migration_hash(),_apply_legacy_names),
        ('0006_source_reuse_rights_gate',_hash(rights_sql),rights_apply),
    ]
    for version,checksum,apply in steps:
        previous=recorded.get(version)
        if previous is not None:
            if previous.strip()!=checksum:
                raise RuntimeError(f'Migration {version} changed after application; add a new migration instead.')
            continue
        apply(connection)
        connection.execute('INSERT INTO phien_ban_migration(ma_phien_ban,ma_bam) VALUES (%s,%s)',(version,checksum))
