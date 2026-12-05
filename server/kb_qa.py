"""Measure retrieval on an isolated Qdrant collection; never approve or publish KB."""
import argparse
import asyncio
import hashlib
import json
import math
import time
from pathlib import Path
from uuid import uuid4

import httpx
from app import load_knowledge
from kb_pipeline import digest, MODEL, REVISION
from vector_store import QdrantKnowledge


def validate_suite(suite, chunk_ids, minimum=10):
    if suite.get('schema_version') != 1:
        raise ValueError('Bộ câu hỏi phải dùng schema_version=1.')
    if not str(suite.get('reviewed_by', '')).strip():
        raise ValueError('Cần người đối chiếu nhãn câu hỏi với tài liệu nguồn.')
    seen = set()
    for split in ('calibration', 'evaluation'):
        cases = suite.get(split, [])
        if not isinstance(cases,list): raise ValueError('Mỗi tập câu hỏi phải là danh sách.')
        counts = {True: 0, False: 0}
        for case in cases:
            if not isinstance(case,dict): raise ValueError('Câu hỏi phải là một object.')
            question = case.get('question', '')
            if not isinstance(question,str): raise ValueError('question phải là văn bản.')
            key = ' '.join(question.casefold().split())
            expected = case.get('expected_ids')
            if not key or len(question) > 1600 or key in seen:
                raise ValueError('Câu hỏi trống, quá dài hoặc trùng giữa các tập.')
            seen.add(key)
            if not isinstance(expected, list) or any(not isinstance(i, str) for i in expected):
                raise ValueError('expected_ids phải là danh sách mã chunk; [] nghĩa là cần từ chối.')
            if len(set(expected)) != len(expected) or not set(expected).issubset(chunk_ids):
                raise ValueError('Nhãn có mã chunk lặp hoặc không thuộc candidate.')
            counts[bool(expected)] += 1
        if min(counts.values()) < minimum:
            raise ValueError(f'{split} cần ít nhất {minimum} câu có nguồn và {minimum} câu cần từ chối.')


def metrics(cases, rankings, threshold):
    positive = negative = hits = false_accepts = accepted_positive = relevant = returned = 0
    for case, ranking in zip(cases, rankings, strict=True):
        ids = [identifier for identifier, score in ranking if score >= threshold]
        expected = set(case['expected_ids'])
        if expected:
            positive += 1
            accepted_positive += bool(ids)
            hits += bool(expected.intersection(ids))
            relevant += len(expected.intersection(ids))
            returned += len(ids)
        else:
            negative += 1
            false_accepts += bool(ids)
    # Keep the legacy hit_at_4 field in saved reports. The rerank config returns
    # only top-1, so consumers should describe this as a hit among returned chunks.
    return {'hit_at_4': hits / positive, 'hit_count': hits,
            'false_accept_rate': false_accepts / negative, 'false_accept_count': false_accepts,
            'positive_accept_rate': accepted_positive / positive,
            'precision_at_returned': relevant / returned if returned else 0,
            'relevant_count': relevant, 'returned_count': returned,
            'positive_count': positive, 'negative_count': negative}


def assess(suite, rankings):
    for split in ('calibration', 'evaluation'):
        if len(rankings[split]) != len(suite[split]):
            raise ValueError('Thiếu kết quả truy xuất.')
        for ranking in rankings[split]:
            if len(ranking) > 4 or len({i for i, _ in ranking}) != len(ranking):
                raise ValueError('Kết quả top-4 không hợp lệ.')
            if any(not math.isfinite(s) or not -1.00001 <= s <= 1.00001 for _, s in ranking):
                raise ValueError('Điểm cosine không hợp lệ.')
    # Fixed engineering gates, declared before reading evaluation labels.
    policy = {'minimum_hit_at_4': .9, 'maximum_false_accept_rate': .05,
              'minimum_precision_at_returned': .75}
    calibration = rankings['calibration']
    scores = {score for ranking in calibration for _, score in ranking}
    candidates = sorted({1e-8, *[s for s in scores if 0 < s <= 1],
                         *[math.nextafter(s, math.inf) for s in scores if 0 < s < 1], 1.0})
    results = [(t, metrics(suite['calibration'], calibration, t)) for t in candidates]
    eligible = [(t, m) for t, m in results if m['false_accept_rate'] <= policy['maximum_false_accept_rate']]
    if not eligible:
        return {'retrieval_passed': False, 'reason': 'Không có ngưỡng đáp ứng tỷ lệ chấp nhận sai.',
                'retrieval_threshold': None, 'policy': policy}
    threshold, calibration_metrics = max(eligible, key=lambda pair: (
        pair[1]['hit_at_4'], pair[1]['precision_at_returned'], pair[0]))
    evaluation = metrics(suite['evaluation'], rankings['evaluation'], threshold)
    passed = all(m['hit_at_4'] >= policy['minimum_hit_at_4'] and
                 m['false_accept_rate'] <= policy['maximum_false_accept_rate'] and
                 m['precision_at_returned'] >= policy['minimum_precision_at_returned']
                 for m in (calibration_metrics, evaluation))
    return {'retrieval_passed': passed, 'retrieval_threshold': threshold, 'policy': policy,
            'calibration': calibration_metrics, 'evaluation': evaluation}


def read_candidate(directory):
    raw = (directory / 'kb.jsonl').read_bytes()
    manifest = json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))
    if hashlib.sha256(raw).hexdigest() != manifest.get('kb_sha256'):
        raise ValueError('Hash candidate không khớp manifest.')
    kb = load_knowledge(directory)
    if not kb.chunks or len(kb.chunks) != manifest.get('chunk_count'):
        raise ValueError('Candidate thiếu chunk hoặc có chunk chưa duyệt.')
    if manifest.get('embedding_model') != MODEL or manifest.get('embedding_revision') != REVISION:
        raise ValueError('Model/revision embedding không đúng hợp đồng BGE-M3.')
    if any(c.loai_noi_dung != 'tai_lieu_y_hoc_chinh_thuc' or not c.pages or not c.provenance for c in kb.chunks):
        raise ValueError('Candidate thiếu nguồn chính thức hoặc provenance trang.')
    return kb, manifest


async def run(directory, suite, mode='dense', index_session_factory=None):
    kb, manifest = read_candidate(directory)
    validate_suite(suite, {c.id for c in kb.chunks})
    from reranking import retrieval_config
    kb.retrieval_config = retrieval_config(mode)
    retriever = QdrantKnowledge(kb)
    retriever.collection = 'qa_tam_' + uuid4().hex
    # This in-memory flag only permits indexing this private temporary collection.
    # It never updates the manifest, production files, PostgreSQL or production collection.
    kb.validated = True
    rankings = {}
    timings = []
    async with httpx.AsyncClient(timeout=90, headers=retriever.headers) as client:
        health = await client.get(retriever.embedding_url.removesuffix('/v1') + '/health')
        health.raise_for_status()
        identity = health.json()
        if (identity.get('model'), identity.get('revision'), identity.get('dimension')) != (MODEL, REVISION, kb.embedding_dim):
            raise ValueError('Dịch vụ embedding sai model/revision/dimension.')
        try:
            if index_session_factory:
                # Spend GPU on bulk embedding, then restore the reranker before
                # the per-question evaluation queries begin.
                async with index_session_factory():
                    await retriever.index()
            else:
                await retriever.index()
            for split in ('calibration', 'evaluation'):
                rankings[split] = []
                for case in suite[split]:
                    started=time.perf_counter()
                    ranking = await retriever.rank(case['question'])
                    timings.append((time.perf_counter()-started)*1000)
                    rankings[split].append([(chunk.id,score) for chunk,score in ranking])
        finally:
            result = await client.delete(f'{retriever.url}/collections/{retriever.collection}')
            if result.status_code not in (200, 404):
                result.raise_for_status()
    return assess(suite, rankings) | {
        'version': kb.version, 'kb_sha256': manifest['kb_sha256'], 'suite_sha256': digest(suite),
        'embedding_model': MODEL, 'embedding_revision': REVISION,
        'search': 'qdrant_exact_cosine_top_4' if mode=='dense' else 'qdrant_exact_cosine_top_20_rerank_top_1',
        'retrieval_config': retriever.config, 'qa_validated': False,
        'latency_ms': {'mean':round(sum(timings)/len(timings),2),'max':round(max(timings),2),'samples':len(timings)},
        'status': 'retrieval_only_awaiting_groundedness_review',
        'note': 'Đạt retrieval không đồng nghĩa đáp án đúng y khoa; chưa công bố KB.'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--suite', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--mode', choices=['dense','rerank'],default='dense')
    args = parser.parse_args()
    suite = json.loads(args.suite.read_text(encoding='utf-8'))
    report = asyncio.run(run(args.candidate, suite,args.mode))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'retrieval_passed': report['retrieval_passed'], 'qa_validated': False,
                      'report': str(args.output)}, ensure_ascii=False))
