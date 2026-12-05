import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

SERVER_ROOT = Path(__file__).resolve().parent
for import_root in (SERVER_ROOT, SERVER_ROOT / 'infra'):
    if str(import_root) not in sys.path:
        sys.path.insert(0, str(import_root))

import infra.verify_backup as verifier


class _Result:
    def __init__(self, one=None, many=None):
        self.one = one
        self.many = many

    def fetchone(self):
        return self.one

    def fetchall(self):
        return self.many


class _Database:
    def execute(self, sql):
        if 'SELECT ma_phien_ban,ten_collection' in sql:
            return _Result((None, None, 0))
        if 'SELECT count(*) FROM phien_ban_migration' in sql:
            return _Result((verifier.EXPECTED_MIGRATION_COUNT,))
        if 'information_schema.tables' in sql:
            return _Result(many=[(name,) for name in verifier.EXPECTED_TABLES])
        if 'information_schema.table_constraints' in sql:
            return _Result((verifier.MIN_EXPECTED_CONSTRAINTS,))
        raise AssertionError(f'Unexpected SQL in backup restore verifier: {sql}')

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def test_postgres_only_verifies_migrations_without_qdrant_or_snapshots(tmp_path, monkeypatch):
    dump = tmp_path / 'postgres.dump'
    dump.write_bytes(b'synthetic postgres backup')
    manifest = {
        'format_version': 1,
        'postgres': {
            'host': '127.0.0.1', 'port': 54329, 'database': 'journal',
            'dump_file': 'postgres.dump', 'dump_sha256': hashlib.sha256(dump.read_bytes()).hexdigest(),
        },
        'qdrant': {
            'url': 'http://127.0.0.1:6333',
            'full_snapshot_file': 'qdrant/full.snapshot',
            'full_snapshot_sha256': 'unused-in-postgres-only-mode',
            'collections': [{'file': 'qdrant/collection.snapshot', 'sha256': 'unused-in-postgres-only-mode'}],
        },
        'active_kb': {'version': None, 'collection': None, 'activation_generation': 0},
    }
    (tmp_path / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')

    monkeypatch.setattr(verifier, 'load_dotenv', lambda *_: None)
    monkeypatch.setattr(verifier, 'postgres_config', lambda *_: {
        'host': '127.0.0.1', 'port': '54329', 'user': 'test', 'password': 'test', 'database': 'journal',
    })
    subprocess_calls = []

    def fake_run(args, **kwargs):
        subprocess_calls.append(args[0])
        return SimpleNamespace(returncode=0, stdout='', stderr='')

    monkeypatch.setattr(verifier.subprocess, 'run', fake_run)
    monkeypatch.setitem(sys.modules, 'psycopg', SimpleNamespace(connect=lambda **_: _Database()))
    monkeypatch.setitem(sys.modules, 'schema_migrations', SimpleNamespace(migrate=lambda _db: None))
    monkeypatch.setenv('DATABASE_URL', 'postgresql://test:test@127.0.0.1:54329/journal')
    monkeypatch.delenv('QDRANT_URL', raising=False)
    monkeypatch.delenv('QDRANT_API_KEY', raising=False)

    result = verifier.verify(tmp_path, postgres_only=True)

    assert result['verified'] is True
    assert result['postgres_migrations'] == verifier.EXPECTED_MIGRATION_COUNT
    assert result['postgres_required_tables'] == len(verifier.EXPECTED_TABLES)
    assert result['qdrant_skipped'] is True
    assert result['qdrant_restored_collections'] == 0
    assert [Path(value).name.lower() for value in subprocess_calls] == ['createdb.exe', 'pg_restore.exe', 'dropdb.exe']


def test_postgres_only_rejects_dump_path_outside_backup(tmp_path, monkeypatch):
    outside = tmp_path.parent / 'outside-postgres.dump'
    outside.write_bytes(b'not part of backup directory')
    (tmp_path / 'manifest.json').write_text(json.dumps({
        'format_version': 1,
        'postgres': {'dump_file': '../outside-postgres.dump', 'dump_sha256': hashlib.sha256(outside.read_bytes()).hexdigest()},
        'qdrant': {'full_snapshot_file': 'qdrant/full.snapshot', 'collections': []},
        'active_kb': {'version': None, 'collection': None, 'activation_generation': 0},
    }), encoding='utf-8')
    monkeypatch.setattr(verifier, 'load_dotenv', lambda *_: None)

    with pytest.raises(ValueError, match='PostgreSQL dump path or hash is invalid'):
        verifier.verify(tmp_path, postgres_only=True)


def test_full_verifier_rejects_qdrant_snapshot_path_outside_backup(tmp_path, monkeypatch):
    dump = tmp_path / 'postgres.dump'
    dump.write_bytes(b'synthetic postgres backup')
    outside = tmp_path.parent / 'outside-qdrant.snapshot'
    outside.write_bytes(b'not part of backup directory')
    (tmp_path / 'manifest.json').write_text(json.dumps({
        'format_version': 1,
        'postgres': {'dump_file': 'postgres.dump', 'dump_sha256': hashlib.sha256(dump.read_bytes()).hexdigest()},
        'qdrant': {
            'full_snapshot_file': '../outside-qdrant.snapshot',
            'full_snapshot_sha256': hashlib.sha256(outside.read_bytes()).hexdigest(),
            'collections': [],
        },
        'active_kb': {'version': None, 'collection': None, 'activation_generation': 0},
    }), encoding='utf-8')
    monkeypatch.setattr(verifier, 'load_dotenv', lambda *_: None)

    with pytest.raises(ValueError, match='Full Qdrant snapshot path or hash is invalid'):
        verifier.verify(tmp_path)
