"""Run against the user's loaded model using a non-medical, synthetic source."""
import asyncio
import json
from app import LMStudio, verified_quotes
from smoke_preflight import require_loaded_model
from test_app import CHUNK

async def main():
    lm=LMStudio()
    await require_loaded_model(lm)
    items=await lm.answer('Nhật ký thử nghiệm dùng mã màu gì?', [CHUNK])
    answer,citations=verified_quotes(items,[CHUNK])
    if not answer or not citations:
        raise RuntimeError('Loaded model did not produce a supported quote')
    print(json.dumps({'model':lm.model,'supported_quotes':len(citations),'passed':True}))

if __name__=='__main__':
    asyncio.run(main())
