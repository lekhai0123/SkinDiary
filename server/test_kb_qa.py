"""Synthetic retrieval tests; no medical corpus or QA flag is produced."""
import json
import math
import hashlib
import asyncio
import httpx
import pytest
from kb_qa import assess, validate_suite, read_candidate, run
from kb_pipeline import MODEL, REVISION
from test_app import CHUNK


def suite():
    return {'schema_version': 1, 'reviewed_by': 'engineering-fixture',
            **{split: [{'question': f'{split} positive {i}', 'expected_ids': ['fixture-1']}
                       for i in range(10)] +
                      [{'question': f'{split} negative {i}', 'expected_ids': []}
                       for i in range(10)] for split in ('calibration', 'evaluation')}}


def rankings(negative=.3):
    return {split: [[('fixture-1', .8)] for _ in range(10)] +
                  [[('fixture-1', negative)] for _ in range(10)]
            for split in ('calibration', 'evaluation')}


def test_threshold_is_chosen_without_evaluation_labels():
    data = suite(); validate_suite(data, {'fixture-1'})
    good = assess(data, rankings())
    shifted = rankings(); shifted['evaluation'][10:] = [[('fixture-1', .9)]] * 10
    bad = assess(data, shifted)
    assert good['retrieval_passed'] and not bad['retrieval_passed']
    assert good['retrieval_threshold'] == bad['retrieval_threshold']
    assert bad['evaluation']['false_accept_rate'] == 1


def test_no_separation_fails_instead_of_enabling_kb():
    assert not assess(suite(), rankings(.8))['retrieval_passed']


@pytest.mark.parametrize('mutation', ['duplicate', 'unknown', 'small', 'reviewer', 'labels'])
def test_invalid_suite_is_rejected(mutation):
    data = suite()
    if mutation == 'duplicate': data['evaluation'][0]['question'] = data['calibration'][0]['question']
    if mutation == 'unknown': data['evaluation'][0]['expected_ids'] = ['not-in-candidate']
    if mutation == 'small': data['evaluation'].pop()
    if mutation == 'reviewer': data['reviewed_by'] = ''
    if mutation == 'labels': data['evaluation'][0]['expected_ids'] = 'fixture-1'
    with pytest.raises(ValueError): validate_suite(data, {'fixture-1'})


def test_nonfinite_evaluation_score_is_rejected():
    data = rankings(); data['evaluation'][0] = [('fixture-1', math.nan)]
    with pytest.raises(ValueError): assess(suite(), data)


def candidate(path):
    chunk = CHUNK.model_copy(update={'loai_noi_dung': 'tai_lieu_y_hoc_chinh_thuc',
                                   'pages': [1], 'provenance': {'fixture': True}})
    raw = (chunk.model_dump_json() + '\n').encode()
    (path/'kb.jsonl').write_bytes(raw)
    manifest = {'version': 'fixture-only', 'kb_sha256': hashlib.sha256(raw).hexdigest(),
                'chunk_count': 1, 'qa_validated': False, 'retrieval_threshold': None,
                'embedding_model': MODEL, 'embedding_revision': REVISION, 'embedding_dim': 1024}
    (path/'manifest.json').write_text(json.dumps(manifest))
    return manifest


def test_candidate_tampering_rejected(tmp_path):
    candidate(tmp_path)
    kb, _ = read_candidate(tmp_path)
    assert not kb.validated
    with (tmp_path/'kb.jsonl').open('ab') as f: f.write(b'\n')
    with pytest.raises(ValueError, match='Hash'): read_candidate(tmp_path)


def test_embedding_revision_mismatch_rejected(tmp_path):
    manifest = candidate(tmp_path); manifest['embedding_revision'] = 'wrong'
    (tmp_path/'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='revision'): read_candidate(tmp_path)


@pytest.mark.parametrize('fail_query', [False, True])
def test_isolated_collection_cleanup_and_no_manifest_mutation(tmp_path, monkeypatch, fail_query):
    candidate(tmp_path)
    original = (tmp_path/'manifest.json').read_bytes()
    requests = []; query_count = 0
    def handler(request):
        nonlocal query_count
        requests.append((request.method, request.url.path))
        path = request.url.path
        if path == '/health':
            return httpx.Response(200, json={'model': MODEL, 'revision': REVISION, 'dimension': 1024})
        if path.endswith('/embeddings'):
                return httpx.Response(200, json={'data': [{'index':0,'embedding': [1.] + [0.] * 1023}]})
        if path.endswith('/points/query'):
            query_count += 1
            if fail_query: return httpx.Response(503)
            score = .8 if (query_count - 1) % 20 < 10 else .3
            return httpx.Response(200, json={'result': {'points': [{'payload': {'id': 'fixture-1'}, 'score': score}]}})
        if request.method == 'GET': return httpx.Response(404)
        return httpx.Response(200, json={'result': True})
    real_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs))
    if fail_query:
        with pytest.raises(httpx.HTTPStatusError): asyncio.run(run(tmp_path, suite()))
    else:
        report = asyncio.run(run(tmp_path, suite()))
        assert report['retrieval_passed'] and not report['qa_validated']
    assert requests[-1][0] == 'DELETE' and '/collections/qa_tam_' in requests[-1][1]
    assert all('/collections/qa_tam_' in p for _, p in requests if '/collections/' in p)
    assert (tmp_path/'manifest.json').read_bytes() == original
