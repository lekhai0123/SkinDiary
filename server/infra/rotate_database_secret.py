"""Rotate the local development password without emitting credentials."""
import os
from pathlib import Path
import secrets
import time
from urllib.parse import urlparse
import psycopg
from psycopg import sql
from dotenv import dotenv_values

ROOT=Path(__file__).resolve().parent.parent
if __name__=='__main__':
    path=ROOT/'.env'; config=dotenv_values(path); uri=config['DATABASE_URL']
    info=urlparse(uri); password=secrets.token_hex(32)
    connection=None
    for _ in range(5):
        try:
            connection=psycopg.connect(uri,connect_timeout=3); break
        except psycopg.OperationalError: time.sleep(1)
    if connection is None: raise SystemExit('Database unavailable; password unchanged.')
    text=path.read_text(encoding='utf-8-sig')
    updated=uri.replace(':'+info.password+'@',':'+password+'@',1)
    if uri==updated or text.count(uri)!=1: raise SystemExit('Unexpected config format; password unchanged.')
    with connection:
        connection.execute(sql.SQL('ALTER ROLE {} PASSWORD {}').format(sql.Identifier(info.username),sql.Literal(password)))
    temporary=path.with_suffix('.env.tmp');temporary.write_text(text.replace(uri,updated),encoding='utf-8');temporary.replace(path)
    with psycopg.connect(updated,connect_timeout=5) as db:
        assert db.execute('SELECT 1').fetchone()[0]==1
    print('Local database password rotated and verified. Restart DB clients to reload .env.')
