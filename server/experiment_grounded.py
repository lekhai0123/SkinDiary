"""Public textbook questions only; compares generators with identical retrieval."""
import asyncio
import json
import time
from pathlib import Path
from app import LMStudio, verified_quotes
from report_rag import report_snapshot
from grounded_generation import GroundedLMStudio

QUESTIONS = [
    'Bệnh vảy nến có những biểu hiện nào?',
    'Bệnh ghẻ lây truyền như thế nào?',
    'Dấu hiệu thường gặp của viêm da cơ địa là gì?',
    'Nguyên nhân gây mụn trứng cá là gì?',
]

async def main():
    kb, retriever = report_snapshot()
    old = LMStudio(); new = GroundedLMStudio()
    results = []
    output = Path(__file__).parent/'experiments/grounded-2026-10-12.json'
    output.parent.mkdir(exist_ok=True)
    for question in QUESTIONS:
        trace=[];new.on_response=trace.append
        ranking = await retriever.rank(question)
        chunks = [chunk for chunk, score in ranking if score >= kb.threshold]
        row = {'question': question, 'sources': [chunk.model_dump(mode='json') | {'score': score} for chunk, score in ranking]}
        for name, model in [('extractive', old), ('grounded', new)]:
            started = time.perf_counter()
            try:
                if name == 'extractive':
                    answer, citations = verified_quotes(await model.answer(question, chunks), chunks)
                else:
                    answer, citations = await model.grounded_answer(question, chunks)
                row[name] = {'answer': answer, 'citations': citations, 'elapsed_seconds': round(time.perf_counter()-started, 2)}
            except (ValueError, KeyError, TypeError, __import__('httpx').HTTPError) as exc:
                row[name] = {'error_type': type(exc).__name__, 'error_reason':str(exc),'elapsed_seconds': round(time.perf_counter()-started, 2)}
            print(json.dumps({'question': question, 'method': name, **{k:v for k,v in row[name].items() if k!='citations'}}, ensure_ascii=False), flush=True)
        results.append(row)
        row['grounded']['public_experiment_raw_output']=trace
        output.write_text(json.dumps({'clinical_validation': False, 'comparison': 'same dense top4; generation only', 'results': results}, ensure_ascii=False, indent=2), encoding='utf-8')

if __name__ == '__main__':
    asyncio.run(main())
