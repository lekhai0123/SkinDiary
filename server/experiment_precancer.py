"""Public textbook relationship regression, not personal health data."""
import asyncio,json
from pathlib import Path
import app
from report_rag import report_snapshot
from grounded_generation import GroundedLMStudio

QUESTION='các loại tổn thương tiền ung thư của SCC'
async def main():
    kb,r=report_snapshot()
    rank=await r.rank(QUESTION)
    matches=[c for c in kb.chunks if any(t in c.text.lower() for t in ['bạch sản','hồng sản','quevrat','queyrat']) or 4608<= (c.chi_so_muc or 0)<=4629]
    print(json.dumps({'ranking':[{'id':c.id,'text':c.text,'title':c.title,'score':s,'pages':c.pages} for c,s in rank],
                      'matches':[{'id':c.id,'text':c.text,'title':c.title,'pages':c.pages,'order':c.chi_so_muc} for c in matches]},ensure_ascii=False,indent=2),flush=True)
    model=GroundedLMStudio();trace=[];model.on_response=trace.append
    retrieved=await r.retrieve(QUESTION)
    answer,citations=await model.grounded_answer(QUESTION,retrieved)
    data={'question':QUESTION,'ranking':[c.model_dump(mode='json')|{'score':s} for c,s in rank], 'matches':[c.model_dump(mode='json') for c in matches],'answer':answer,'citations':citations,'trace':trace}
    data['retrieved']=[c.model_dump(mode='json') for c in retrieved]
    Path('experiments/precancer-after.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'answer':answer,'trace':trace},ensure_ascii=False),flush=True)
if __name__=='__main__':asyncio.run(main())
