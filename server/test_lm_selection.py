import asyncio,json
import pytest
import app
from test_app import CHUNK

def test_native_selection_returns_original_quotes_without_storing_chat(monkeypatch):
    monkeypatch.setenv('LM_STUDIO_API_TOKEN','fixture-chat-token')
    class Client:
        def __init__(self,**kwargs):assert kwargs['headers']=={'Authorization':'Bearer fixture-chat-token'}
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def post(self,url,json):
            assert url.endswith('/api/v1/chat')
            assert json['reasoning']=='off' and json['store'] is False
            sentences=__import__('json').loads(json['input'])['sentences']
            selected=sentences[0]['id']
            class Response:
                def raise_for_status(self):pass
                def json(self):return {'output':[{'type':'message','content':'```json\n'+__import__('json').dumps({'selected':[selected,selected]})+'\n```'}]}
            return Response()
    monkeypatch.setattr(app.httpx,'AsyncClient',Client)
    items=asyncio.run(app.LMStudio().answer('fixture',[CHUNK]))
    assert len(items)==1 and items[0]['source_id']==CHUNK.id
    assert items[0]['quote'] in CHUNK.text
    assert app.verified_quotes(items,[CHUNK])[1]
