"""PostgreSQL storage for device-encrypted observations. No SQLite fallback."""
import base64
import hashlib
import re
from uuid import UUID
from typing import Literal
import psycopg
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from schema_tieng_viet import chuyen_doi_ten
from schema_migrations import migrate
from api_errors import api_error_responses

class Observation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    id: UUID
    payload: str=Field(min_length=40,max_length=12_000_000)

class DeleteBatch(BaseModel):
    model_config=ConfigDict(extra='forbid')
    ids:list[UUID]=Field(max_length=250)

class JournalRecord(BaseModel):
    model_config=ConfigDict(extra='forbid')
    id: UUID
    payload: str = Field(min_length=40,max_length=12_000_000)

class JournalListReply(BaseModel):
    model_config=ConfigDict(extra='forbid')
    items:list[JournalRecord]

class JournalSavedReply(BaseModel):
    model_config=ConfigDict(extra='forbid')
    saved:Literal[True]

class JournalDeletedReply(BaseModel):
    model_config=ConfigDict(extra='forbid')
    deleted:Literal[True]

class PostgresJournal:
    def __init__(self,dsn:str): self.dsn=dsn
    def initialize(self):
        with psycopg.connect(self.dsn) as connection:
            migrate(connection)
    def all(self,owner):
        with psycopg.connect(self.dsn) as connection:
            rows=connection.execute('SELECT ma_ghi_nhan,du_lieu_ma_hoa FROM lan_ghi_nhan WHERE ma_thiet_bi=%s ORDER BY ma_ghi_nhan',(owner,)).fetchall()
        return [{'id':str(identifier),'payload':base64.b64encode(bytes(payload)).decode()} for identifier,payload in rows]
    def insert(self,owner,identifier,payload):
        with psycopg.connect(self.dsn) as connection:
            connection.execute('INSERT INTO thiet_bi(ma_thiet_bi) VALUES (%s) ON CONFLICT DO NOTHING',(owner,))
            # Serialize a device's quota/insert so concurrent requests cannot bypass it.
            connection.execute('SELECT ma_thiet_bi FROM thiet_bi WHERE ma_thiet_bi=%s FOR UPDATE',(owner,))
            count=connection.execute('SELECT count(*) FROM lan_ghi_nhan WHERE ma_thiet_bi=%s',(owner,)).fetchone()[0]
            if count>=250: raise HTTPException(409,'Đã đạt giới hạn 250 ảnh của bản kỹ thuật.')
            try: connection.execute('INSERT INTO lan_ghi_nhan(ma_thiet_bi,ma_ghi_nhan,du_lieu_ma_hoa) VALUES (%s,%s,%s)',(owner,identifier,payload))
            except psycopg.errors.UniqueViolation: raise HTTPException(409,'Bản ghi đã tồn tại.')
    def delete(self,owner,ids=None):
        with psycopg.connect(self.dsn) as connection:
            if ids is None: connection.execute('DELETE FROM lan_ghi_nhan WHERE ma_thiet_bi=%s',(owner,))
            else: connection.execute('DELETE FROM lan_ghi_nhan WHERE ma_thiet_bi=%s AND ma_ghi_nhan=ANY(%s::uuid[])',(owner,ids))

def journal_router(store:PostgresJournal|None):
    router=APIRouter(prefix='/api/journal')
    def owner(authorization):
        if not authorization or not re.fullmatch(r'Bearer [A-Za-z0-9_-]{40,128}',authorization): raise HTTPException(401,'Thiếu khóa truy cập thiết bị.')
        return hashlib.sha256(authorization[7:].encode()).hexdigest()
    def database():
        if store is None: raise HTTPException(503,'Chưa cấu hình PostgreSQL.')
        return store
    @router.get('',response_model=JournalListReply,responses=api_error_responses(401,503))
    def read(authorization:str|None=Header(default=None)):
        identity=owner(authorization)
        return {'items':database().all(identity)}
    @router.post('',response_model=JournalSavedReply,responses=api_error_responses(401,409,422,503))
    def write(item:Observation,authorization:str|None=Header(default=None)):
        identity=owner(authorization)
        try: payload=base64.b64decode(item.payload,validate=True)
        except ValueError: raise HTTPException(422,'Ciphertext không hợp lệ.')
        if len(payload)>8_000_000 or payload[0]!=12: raise HTTPException(422,'Ciphertext không hợp lệ.')
        database().insert(identity,item.id,payload)
        return {'saved':True}
    @router.post('/delete',response_model=JournalDeletedReply,responses=api_error_responses(401,422,503))
    def delete_batch(item:DeleteBatch,authorization:str|None=Header(default=None)):
        identity=owner(authorization);database().delete(identity,item.ids)
        return {'deleted':True}
    @router.delete('',response_model=JournalDeletedReply,responses=api_error_responses(401,503))
    def clear(authorization:str|None=Header(default=None)):
        identity=owner(authorization);database().delete(identity)
        return {'deleted':True}
    return router
