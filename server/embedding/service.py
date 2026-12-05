"""Local CPU BGE-M3 dense embedding service; no question logging or persistence."""
from contextlib import asynccontextmanager
import threading
import os
import torch
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from transformers import AutoModel, AutoTokenizer
from model_device_control import DeviceTransitionError, authorized_control_token, transition_model

MODEL='BAAI/bge-m3'
REVISION='5617a9f61b028005a4858fdac845db406aefb181'
MAX_TOKENS=1024
lock=threading.Lock()

@asynccontextmanager
async def lifespan(app):
    torch.set_num_threads(4)
    app.state.tokenizer=AutoTokenizer.from_pretrained(MODEL,revision=REVISION,trust_remote_code=False)
    requested=os.environ.get('EMBEDDING_DEVICE','cpu')
    if requested not in ('cpu','cuda'):raise ValueError('Unsupported embedding device')
    if requested=='cuda' and not torch.cuda.is_available():raise RuntimeError('CUDA is unavailable')
    app.state.device=requested
    app.state.model=AutoModel.from_pretrained(MODEL,revision=REVISION,trust_remote_code=False,weights_only=True).eval()
    if requested == 'cuda':
        try: transition_model(app.state.model,torch,'cpu','cuda',minimum_gpu_free_mib=3072,minimum_cpu_free_mib=3072)
        except DeviceTransitionError as exc: raise RuntimeError('Embedding CUDA startup refused: '+exc.code) from None
    app.state.device=requested
    yield

app=FastAPI(lifespan=lifespan)

class Request(BaseModel):
    model_config=ConfigDict(extra='forbid')
    model:str
    input:str | list[str]

class DeviceRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    device:str=Field(pattern='^(cpu|cuda)$')

@app.get('/health')
def health():return {'model':MODEL,'revision':REVISION,'dimension':1024,'device':app.state.device,'max_tokens':MAX_TOKENS,
                     'device_control_enabled':bool(os.environ.get('MODEL_CONTROL_TOKEN'))}

@app.post('/control/device')
def change_device(request:DeviceRequest,x_model_control_token:str|None=Header(default=None)):
    if not authorized_control_token(x_model_control_token):
        raise HTTPException(404,'Endpoint không khả dụng.')
    with lock:
        current=app.state.device
        try:
            result=transition_model(app.state.model,torch,current,request.device,
                minimum_gpu_free_mib=3072,minimum_cpu_free_mib=3072)
        except DeviceTransitionError as exc:
            status=409 if exc.code in ('cuda_unavailable','insufficient_gpu_headroom','insufficient_system_memory','cuda_memory_unavailable') else 503
            raise HTTPException(status,{'code':exc.code,'message':'Không thể đổi thiết bị model an toàn.'}) from None
        app.state.device=result['device']
        return {'device':app.state.device,'cuda_free_mib':result['cuda_free_mib']}

@app.post('/v1/embeddings')
def embed(request:Request):
    if request.model!=MODEL:raise HTTPException(400,'Embedding model mismatch')
    with lock:
        texts=[request.input] if isinstance(request.input,str) else request.input
        if not 1<=len(texts)<=8 or any(not t.strip() or len(t)>12000 for t in texts):raise HTTPException(422,'Expected 1 to 8 nonempty texts up to 12000 characters each')
        encoded=app.state.tokenizer(texts,padding=True,truncation=False,return_tensors='pt')
        if encoded['input_ids'].shape[1]>MAX_TOKENS:raise HTTPException(422,'Chunk too long: split into smaller source-preserving chunks before indexing')
        encoded={k:v.to(app.state.device) for k,v in encoded.items()}
        with torch.inference_mode():
            output=app.state.model(**encoded)
            embedding=torch.nn.functional.normalize(output.last_hidden_state[:,0],p=2,dim=1).cpu().tolist()
        return {'object':'list','model':MODEL,'data':[{'object':'embedding','index':i,'embedding':v} for i,v in enumerate(embedding)]}

@app.post('/tokenize')
def tokenize(request:Request):
    if request.model!=MODEL:raise HTTPException(400,'Embedding model mismatch')
    if not isinstance(request.input,str) or not request.input.strip() or len(request.input)>12000:raise HTTPException(422,'Expected nonempty text')
    with lock:
        count=len(app.state.tokenizer.encode(request.input,add_special_tokens=True,truncation=False))
    return {'model':MODEL,'revision':REVISION,'tokens':count,'max_tokens':MAX_TOKENS}
