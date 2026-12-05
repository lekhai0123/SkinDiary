"""Measure an unpublished report-QA request without printing medical text."""
import asyncio
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


async def main(question):
    from dotenv import load_dotenv
    load_dotenv(ROOT / '.env')
    from report_rag import report_snapshot
    from grounded_generation import GroundedLMStudio

    started = time.perf_counter()
    kb, retriever = report_snapshot()
    snapshot_seconds = time.perf_counter() - started
    retrieval_started = time.perf_counter()
    chunks = await retriever.retrieve(question)
    retrieval_seconds = time.perf_counter() - retrieval_started
    print({'stage': 'retrieval', 'seconds': round(retrieval_seconds, 3),
           'snapshot_seconds': round(snapshot_seconds, 3), 'count': len(chunks),
           'sources': [{'pages': c.pages, 'section': c.section,
                        'characters': len(c.text)} for c in chunks]})
    if not chunks:
        return
    model = GroundedLMStudio()
    responses = []
    model.on_response = responses.append
    model_started = time.perf_counter()
    try:
        answer, citations = await model.grounded_answer(question, chunks)
        print({'stage': 'generation', 'seconds': round(time.perf_counter() - model_started, 3),
               'status': 'answered' if answer else 'refused', 'citations': len(citations),
               'answer_characters': len(answer or '')})
    except Exception as exc:
        response = getattr(exc, 'response', None)
        meta = responses[-1] if responses else ''
        raw = meta if isinstance(meta, str) else ''
        position = getattr(exc, 'pos', 0)
        print({'stage': 'generation', 'seconds': round(time.perf_counter() - model_started, 3),
               'status': 'error', 'error_type': type(exc).__name__,
               'upstream_http_status': getattr(response, 'status_code', None),
               'model_finish_reason': None,
               'model_output_length': len(raw),
               'model_output_at_error': position if raw else None})


if __name__ == '__main__':
    if len(sys.argv) > 1:
        raise SystemExit('For privacy, enter the question at the hidden prompt instead of passing it as a command-line argument.')
    from getpass import getpass
    asyncio.run(main(getpass('Question (input hidden): ')))
