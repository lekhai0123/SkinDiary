"""Exercise the local LM Studio QA-suggestion path without persisting a draft."""
import asyncio
import json
from qa_drafts import suggest,checked_suggestions


async def main():
    sources=[{'id':f'engineering-source-{index}',
        'text':f'Engineering fixture {index} states that the sample journal uses color {index % 3} for its demonstration entry. This text is synthetic and is not medical evidence.'}
        for index in range(10)]
    generated=await suggest(sources,'calibration')
    questions=checked_suggestions(generated,sources)
    assert len(questions)==20
    assert {question['expected_ids'][0] for question in questions if question['expected_ids']}=={source['id'] for source in sources}
    assert all(question['question'].strip() for question in questions)
    print(json.dumps({'model':'local LM Studio','suggestions':len(questions),'persisted':False,'reviewed':False,'passed':True}))


if __name__=='__main__':
    asyncio.run(main())
