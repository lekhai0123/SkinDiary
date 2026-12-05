"""Synthetic ASGI integration: concurrent chats must overlap through HTTP dependencies."""
import asyncio
import json
from collections import defaultdict

import httpx
from fastapi import FastAPI, Request

from app import Knowledge, create_app
from grounded_generation import GroundedLMStudio
from reranking import MAX_TOKENS, MODEL as RERANKER_MODEL, REVISION as RERANKER_REVISION, retrieval_config
from test_app import CHUNK
from vector_store import QdrantKnowledge


def test_two_chat_requests_overlap_embedding_qdrant_reranker_and_llm(monkeypatch):
    service = FastAPI()
    active = defaultdict(int)
    maximum = defaultdict(int)

    async def delay(stage):
        active[stage] += 1
        maximum[stage] = max(maximum[stage], active[stage])
        try:
            await asyncio.sleep(0.03)
        finally:
            active[stage] -= 1

    @service.post('/v1/embeddings')
    async def embeddings(request: Request):
        body = await request.json()
        await delay('embedding')
        return {'data': [{'index': index, 'embedding': [1.0] * 1024}
                         for index, _ in enumerate(body['input'])]}

    @service.post('/collections/{collection}/points/query')
    async def query_points(request: Request):
        await delay('qdrant')
        return {'result': {'points': [{'payload': {'id': CHUNK.id}, 'score': 0.9}]}}

    @service.post('/rerank')
    async def rerank(request: Request):
        body = await request.json()
        await delay('reranker')
        return {
            'model': RERANKER_MODEL,
            'revision': RERANKER_REVISION,
            'max_tokens': MAX_TOKENS,
            'normalization': 'sigmoid_logit',
            'results': [{'id': item['id'], 'score': 0.95} for item in body['documents']],
        }

    @service.post('/api/v1/chat')
    async def local_llm(request: Request):
        body = await request.json()
        system = body['system_prompt']
        stage = 'verification' if 'Kiểm tra từng ý trả lời' in system else 'generation'
        await delay(stage)
        result = {'supported': [True]} if stage == 'verification' else {
            'claims': [{'text': CHUNK.text, 'source_refs': ['S1']}]
        }
        return {'output': [{'type': 'message', 'content': json.dumps(result, ensure_ascii=False)}]}

    monkeypatch.setenv('EMBEDDING_URL', 'http://fixture/v1')
    monkeypatch.setenv('QDRANT_URL', 'http://fixture')
    monkeypatch.setenv('QDRANT_COLLECTION', 'fixture')
    monkeypatch.setenv('RERANKER_URL', 'http://fixture')
    monkeypatch.setenv('LM_STUDIO_URL', 'http://fixture/v1')
    monkeypatch.setenv('LM_STUDIO_MODEL', 'fixture-llm')

    original_async_client = httpx.AsyncClient

    def service_client(**kwargs):
        return original_async_client(
            transport=httpx.ASGITransport(app=service), base_url='http://fixture', **kwargs)

    monkeypatch.setattr(httpx, 'AsyncClient', service_client)
    kb = Knowledge([CHUNK], 'engineering-fixture', True, 0.5, 'BAAI/bge-m3', 1024,
                   retrieval_config=retrieval_config('rerank'))
    app = create_app(kb, GroundedLMStudio(), retriever=QdrantKnowledge(kb))

    async def send_concurrently():
        async with original_async_client(
            transport=httpx.ASGITransport(app=app), base_url='http://api.fixture') as client:
            return await asyncio.gather(*[
                client.post('/api/chat', json={'question': f'What does the engineering fixture say? {index}'})
                for index in range(2)
            ])

    responses = asyncio.run(send_concurrently())
    assert [response.status_code for response in responses] == [200, 200]
    assert [response.json()['status'] for response in responses] == ['answered', 'answered']
    assert all(response.json()['citations'][0]['id'] == CHUNK.id for response in responses)
    assert {stage: maximum[stage] for stage in ('embedding', 'qdrant', 'reranker', 'generation', 'verification')} == {
        'embedding': 2, 'qdrant': 2, 'reranker': 2, 'generation': 2, 'verification': 2,
    }
