"""Exercise native Gemma synthesis and source-support check on a synthetic fixture."""
import asyncio
import json
from grounded_generation import GroundedLMStudio
from test_app import CHUNK


async def main():
    answer,citations=await GroundedLMStudio().grounded_answer(
        'Nhật ký thử nghiệm dùng mã màu gì?',[CHUNK])
    if not answer or not citations or any(citation['quote'] not in CHUNK.text for citation in citations):
        raise RuntimeError('Grounded generation did not return a supported canonical citation')
    print(json.dumps({'model':'local LM Studio','generation':'grounded','citations':len(citations),'persisted':False,'passed':True}))


if __name__=='__main__':
    asyncio.run(main())
