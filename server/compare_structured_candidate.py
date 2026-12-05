"""Small public engineering comparison; never marks clinical QA passed."""
import asyncio,json,time,unicodedata
from pathlib import Path
import app
from report_rag import report_snapshot
from structured_report import snapshot,FOLDER
from kb_release import build_candidate
from admin_store import AdminStore
from grounded_generation import GroundedLMStudio
import os
import sys

QUESTIONS=['Bệnh SCC là gì?','các loại tổn thương tiền ung thư của SCC',
           'Nguyên nhân gây mụn trứng cá là gì?','Bệnh ghẻ lây truyền như thế nào?',
           'Dấu hiệu thường gặp của viêm da cơ địa là gì?', 'Bệnh vảy nến có những biểu hiện nào?']
async def main():
    old_kb,old=report_snapshot()
    config=json.loads((FOLDER/'report-config.json').read_text(encoding='utf-8'))
    if not config['ready']:raise ValueError('Index incomplete')
    with AdminStore(os.environ['DATABASE_URL']).connect() as db:body,manifest=build_candidate(db,config['version'])
    new_kb,new=snapshot(config,body,manifest)
    data={'clinical_validation':False,'questions':[],'old_hash':old.activation,'new_hash':new.activation}
    model=GroundedLMStudio()
    baseline=json.loads(Path('experiments/structured-comparison.json').read_text(encoding='utf-8')) if '--new-only' in sys.argv else None
    if baseline and baseline['old_hash']!=old.activation:raise ValueError('Baseline source mismatch')
    for question in QUESTIONS:
        row={'question':question}
        if baseline:
            row['old']=next(item['old'] for item in baseline['questions'] if item['question']==question)
        for name,r in ([('structured',new)] if baseline else [('old',old),('structured',new)]):
            trace=[];model.on_response=trace.append;started=time.perf_counter()
            ranking=await r.rank(question);chunks=await r.retrieve(question)
            try:
                answer,citations=await model.grounded_answer(question,chunks)
                result={'answer':answer,'citations':citations,'status':'answered' if answer else 'refused'}
            except (ValueError,KeyError,TypeError,__import__('httpx').HTTPError) as exc:
                result={'status':'error','error':type(exc).__name__,'reason':str(exc)}
            result.update(seconds=round(time.perf_counter()-started,2),ranking=[{'id':c.id,'score':score,'title':c.title,'pages':c.pages} for c,score in ranking],
                retrieved=[c.model_dump(mode='json') for c in chunks],public_trace=trace)
            row[name]=result
            print(json.dumps({'question':question,'method':name,'status':result['status'],'answer':result.get('answer'),'seconds':result['seconds']},ensure_ascii=False),flush=True)
        data['questions'].append(row)
        Path('experiments/structured-comparison.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__':asyncio.run(main())
