import asyncio
from types import SimpleNamespace
import httpx
import pytest
from reranking import MODEL,REVISION,MAX_TOKENS,retrieval_config,checked_config,RerankClient
from vector_store import QdrantKnowledge


def response(results,**changes):
    return {'model':MODEL,'revision':REVISION,'max_tokens':MAX_TOKENS,'normalization':'sigmoid_logit','results':results}|changes


def test_pin_configuration_rejects_unreviewed_changes():
    assert checked_config()['mode']=='dense'
    config=retrieval_config('rerank')
    assert config['candidate_k']==20 and config['top_k']==1
    for changes in [{'candidate_k':30},{'revision':'unreviewed'},{'score':'cosine'},{'top_k':5}]:
        with pytest.raises(ValueError): checked_config(config|changes)


@pytest.mark.parametrize('body',[
    response([{'id':'a','score':.8}],revision='other'),
    response([{'id':'invented','score':.8}]),
    response([{'id':'a','score':.8},{'id':'a','score':.7}]),
    response([]),response([{'id':'a','score':float('nan')}]),
    response([{'id':'a','score':True}]),response([{'id':'a','score':1.1}])])
def test_invalid_results_cannot_become_evidence(monkeypatch,body):
    real=httpx.AsyncClient
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kwargs:real(transport=httpx.MockTransport(lambda r:httpx.Response(200,json=body)),**kwargs))
    chunk=SimpleNamespace(id='a',title='Canonical title',text='Canonical text')
    # JSON cannot contain NaN, so use a text body for this case.
    if any(isinstance(r.get('score'),float) and str(r['score'])=='nan' for r in body['results']):
        import json
        monkeypatch.setattr(httpx,'AsyncClient',lambda **kwargs:real(transport=httpx.MockTransport(lambda r:httpx.Response(200,text=json.dumps(body))),**kwargs))
    with pytest.raises(ValueError): asyncio.run(RerankClient().score('question',[chunk]))


def test_rerank_uses_canonical_text_and_new_score_threshold(monkeypatch):
    import json
    chunks=[SimpleNamespace(id=i,title='Title',text='Canonical '+i) for i in ('a','b')]
    kb=SimpleNamespace(chunks=chunks,version='fixture',validated=True,threshold=.6,
                       embedding_model='BAAI/bge-m3',embedding_dim=1024,retrieval_config=retrieval_config('rerank'))
    def handle(request):
        data=json.loads(request.content)
        if request.url.path.endswith('/embeddings'):
                return httpx.Response(200,json={'data':[{'index':0,'embedding':[1.]*1024}]})
        if request.url.path.endswith('/points/query'):
            assert data['limit']==20 and 'score_threshold' not in data
            return httpx.Response(200,json={'result':{'points':[
                {'payload':{'id':'a','text':'tampered vector evidence'},'score':.9},
                {'payload':{'id':'unknown'},'score':.8},
                {'payload':{'id':'b'},'score':.1}]}})
        assert [d['text'] for d in data['documents']]==['Title\nCanonical a','Title\nCanonical b']
        return httpx.Response(200,json=response([{'id':'a','score':.2},{'id':'b','score':.95}]))
    real=httpx.AsyncClient
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kwargs:real(transport=httpx.MockTransport(handle),**kwargs))
    assert asyncio.run(QdrantKnowledge(kb).retrieve('question'))==[chunks[1]]


def test_reranker_failure_does_not_fall_back_to_cosine(monkeypatch):
    real=httpx.AsyncClient
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kwargs:real(transport=httpx.MockTransport(lambda r:httpx.Response(503)),**kwargs))
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(RerankClient().score('question',[SimpleNamespace(id='a',title='Title',text='Text')]))
