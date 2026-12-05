"""Pinned retrieval policy and strict local reranker client."""
import math
import os
import httpx

MODEL = 'BAAI/bge-reranker-v2-m3'
REVISION = '953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e'
MAX_TOKENS = 2048


def retrieval_config(mode='dense'):
    if mode == 'dense':
        return {'mode':'dense','candidate_k':4,'top_k':4,'score':'cosine'}
    if mode == 'rerank':
        # The reviewed retrieval suite returned semantically similar passages
        # that did not contribute to the direct answer. Keep the best reranked
        # passage to reduce distractors and improve citation precision.
        return {'mode':'rerank','candidate_k':20,'top_k':1,'score':'sigmoid_logit',
                'model':MODEL,'revision':REVISION,'max_tokens':MAX_TOKENS}
    raise ValueError('Unsupported retrieval mode')


def checked_config(value=None):
    if value is None:
        return retrieval_config()
    if not isinstance(value,dict) or value != retrieval_config(value.get('mode')):
        raise ValueError('Retrieval configuration does not match the pinned contract')
    return dict(value)


class RerankClient:
    def __init__(self):
        self.url=os.environ.get('RERANKER_URL','http://127.0.0.1:8768').rstrip('/')

    async def score(self,question,chunks):
        documents=[{'id':c.id,'text':c.title+'\n'+c.text} for c in chunks]
        async with httpx.AsyncClient(timeout=60) as client:
            response=await client.post(self.url+'/rerank',json={
                'model':MODEL,'revision':REVISION,'query':question,'documents':documents})
            response.raise_for_status();body=response.json()
        if (body.get('model'),body.get('revision'),body.get('max_tokens'),body.get('normalization')) != (MODEL,REVISION,MAX_TOKENS,'sigmoid_logit'):
            raise ValueError('Reranker model/revision mismatch')
        results=body['results'];by_id={c.id:c for c in chunks};scores={}
        for item in results:
            identifier=item['id'];score=item['score']
            if identifier not in by_id or identifier in scores or isinstance(score,bool) or not isinstance(score,(int,float)) or not math.isfinite(score) or not 0 <= score <= 1:
                raise ValueError('Invalid reranker result')
            scores[identifier]=score
        if set(scores)!=set(by_id):
            raise ValueError('Reranker omitted evidence')
        return sorted([(c,scores[c.id]) for c in chunks],key=lambda pair:-pair[1])
