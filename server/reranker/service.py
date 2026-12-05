"""Local cross-encoder inference. No question logging or document persistence."""
from contextlib import asynccontextmanager
import os
import threading
import time
import torch
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from transformers import AutoModelForSequenceClassification, AutoTokenizer
from model_device_control import DeviceTransitionError, authorized_control_token, transition_model
from reranking import MODEL, REVISION, MAX_TOKENS

lock=threading.Lock()

@asynccontextmanager
async def lifespan(app):
    torch.set_num_threads(2)
    requested=os.environ.get('RERANKER_DEVICE','cuda')
    if requested not in ('cpu','cuda'):raise ValueError('Unsupported reranker device')
    if requested=='cuda' and not torch.cuda.is_available():raise RuntimeError('CUDA is unavailable')
    app.state.tokenizer=AutoTokenizer.from_pretrained(MODEL,revision=REVISION,local_files_only=True,
        cache_dir='reranker/cache/hub',trust_remote_code=False)
    app.state.model=AutoModelForSequenceClassification.from_pretrained(MODEL,revision=REVISION,
        local_files_only=True,cache_dir='reranker/cache/hub',trust_remote_code=False,
        weights_only=True,dtype=torch.float32).eval()
    if requested=='cuda':
        try:transition_model(app.state.model,torch,'cpu','cuda',minimum_gpu_free_mib=2048,minimum_cpu_free_mib=2048)
        except DeviceTransitionError as exc:raise RuntimeError('Reranker CUDA startup refused: '+exc.code) from None
    app.state.device=requested
    yield

app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None)

class Document(BaseModel):
    model_config=ConfigDict(extra='forbid')
    id:str=Field(min_length=1,max_length=200)
    text:str=Field(min_length=1,max_length=6000)
class Request(BaseModel):
    model_config=ConfigDict(extra='forbid')
    model:str
    revision:str
    query:str=Field(min_length=1,max_length=1600)
    documents:list[Document]=Field(min_length=1,max_length=20)

class DeviceRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    device:str=Field(pattern='^(cpu|cuda)$')

@app.get('/health')
def health():
    return {'model':MODEL,'revision':REVISION,'device':app.state.device,'max_tokens':MAX_TOKENS,
            'normalization':'sigmoid_logit','device_control_enabled':bool(os.environ.get('MODEL_CONTROL_TOKEN'))}

@app.post('/control/device')
def change_device(request:DeviceRequest,x_model_control_token:str|None=Header(default=None)):
    if not authorized_control_token(x_model_control_token):
        raise HTTPException(404,'Endpoint không khả dụng.')
    with lock:
        current=app.state.device
        try:
            result=transition_model(app.state.model,torch,current,request.device,
                minimum_gpu_free_mib=2048,minimum_cpu_free_mib=2048)
        except DeviceTransitionError as exc:
            status=409 if exc.code in ('cuda_unavailable','insufficient_gpu_headroom','insufficient_system_memory','cuda_memory_unavailable') else 503
            raise HTTPException(status,{'code':exc.code,'message':'Không thể đổi thiết bị model an toàn.'}) from None
        app.state.device=result['device']
        return {'device':app.state.device,'cuda_free_mib':result['cuda_free_mib']}

@app.post('/rerank')
def rerank(request:Request):
    if (request.model,request.revision)!=(MODEL,REVISION):
        raise HTTPException(400,'Reranker identity mismatch')
    if len({d.id for d in request.documents})!=len(request.documents):
        raise HTTPException(422,'Duplicate document ids')
    start=time.perf_counter();results=[]
    with lock:
        # Validate every pair before inference; never silently truncate evidence.
        encoded=[]
        for document in request.documents:
            pair=app.state.tokenizer(request.query,document.text,truncation=False,return_tensors='pt')
            if pair['input_ids'].shape[1]>MAX_TOKENS:
                raise HTTPException(422,'Question/document pair exceeds reranker token budget')
            encoded.append(pair)
        with torch.inference_mode():
            for document,pair in zip(request.documents,encoded):
                pair={key:value.to(app.state.device) for key,value in pair.items()}
                score=torch.sigmoid(app.state.model(**pair).logits.float().reshape(-1)[0]).item()
                results.append({'id':document.id,'score':score})
    return {'model':MODEL,'revision':REVISION,'max_tokens':MAX_TOKENS,'normalization':'sigmoid_logit',
            'results':results,'seconds':round(time.perf_counter()-start,3)}
