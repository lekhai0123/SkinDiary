"""Qdrant dense retrieval; embedding identity/dimension are an explicit contract."""
import os
import math
from uuid import NAMESPACE_URL, uuid5
import httpx
from reranking import checked_config, RerankClient
from source_aliases import expand_question
from section_retrieval import expand_sections, section_list_chunks



class QdrantKnowledge:
    def query_filter(self,question):
        return {'must':[{'key':'kb_version','match':{'value':self.kb.version}},{'key':'verified','match':{'value':True}}]}
    def __init__(self,kb):
        self.kb=kb
        self.config=checked_config(getattr(kb,'retrieval_config',None))
        self.url=os.environ.get('QDRANT_URL','http://127.0.0.1:6333').rstrip('/')
        self.headers={'api-key':os.environ.get('QDRANT_API_KEY','')}
        self.collection=os.environ.get('QDRANT_COLLECTION','skindiary_kb_bge_m3')
        self.model=os.environ.get('EMBEDDING_MODEL','BAAI/bge-m3')
        self.dim=int(os.environ.get('EMBEDDING_DIM','1024'))
        self.embedding_url=os.environ.get('EMBEDDING_URL','http://127.0.0.1:1234/v1').rstrip('/')

    async def readiness_state(self):
        """Check configured retrieval dependencies without embedding or reranking user text."""
        try:
            async with httpx.AsyncClient(timeout=2.0,headers=self.headers) as client:
                embedding=await client.get(self.embedding_url.removesuffix('/v1')+'/health')
                embedding.raise_for_status()
                identity=embedding.json()
                if (identity.get('model'),identity.get('revision'),identity.get('dimension')) != (
                    self.model,'5617a9f61b028005a4858fdac845db406aefb181',self.dim
                ):
                    return 'identity_mismatch'

                collection=await client.get(f'{self.url}/collections/{self.collection}')
                collection.raise_for_status()
                vectors=collection.json()['result']['config']['params']['vectors']
                if vectors.get('size')!=self.dim or vectors.get('distance')!='Cosine':
                    return 'identity_mismatch'
                count=await client.post(f'{self.url}/collections/{self.collection}/points/count',json={
                    'exact':True,'filter':self.query_filter('')
                })
                count.raise_for_status()
                indexed_count=count.json()['result']['count']
                if type(indexed_count) is not int or indexed_count != len(self.kb.chunks):
                    return 'not_indexed'

                if self.config['mode']=='rerank':
                    reranker_url=os.environ.get('RERANKER_URL','http://127.0.0.1:8768').rstrip('/')
                    reranker=await client.get(reranker_url+'/health')
                    reranker.raise_for_status()
                    state=reranker.json()
                    if (state.get('model'),state.get('revision'),state.get('max_tokens'),state.get('normalization')) != (
                        self.config['model'],self.config['revision'],self.config['max_tokens'],'sigmoid_logit'
                    ) or state.get('device') not in ('cpu','cuda'):
                        return 'identity_mismatch'
            return 'ready'
        except (httpx.HTTPError,ValueError,KeyError,TypeError):
            return 'unavailable'
    async def vector(self,text):
        return (await self.vector_batch([text]))[0]
    async def vector_batch(self,texts,client=None):
        if not 1<=len(texts)<=8: raise ValueError('Embedding batches must contain 1 to 8 texts')
        async def request(session):
            response=await session.post(self.embedding_url+'/embeddings',json={'model':self.model,'input':texts})
            response.raise_for_status();data=response.json()['data']
            if len(data)!=len(texts): raise ValueError('Embedding count does not match request')
            vectors=[]
            for index,item in enumerate(data):
                if not isinstance(item,dict): raise ValueError('Invalid embedding response item')
                vector=item.get('embedding')
                if type(item.get('index')) is not int or item['index']!=index or not isinstance(vector,list) or len(vector)!=self.dim or any(
                    isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) for value in vector):
                    raise ValueError('Embedding index, dimension or values do not match collection')
                vectors.append(vector)
            return vectors
        if client is not None: return await request(client)
        async with httpx.AsyncClient(timeout=90) as session: return await request(session)
    async def ensure_collection(self):
        async with httpx.AsyncClient(timeout=30,headers=self.headers) as client:
            response=await client.get(f'{self.url}/collections/{self.collection}')
            if response.status_code==404:
                response=await client.put(f'{self.url}/collections/{self.collection}',json={'vectors':{'size':self.dim,'distance':'Cosine'}})
                response.raise_for_status()
            else:
                response.raise_for_status()
                config=response.json()['result']['config']['params']['vectors']
                if config['size']!=self.dim or config['distance']!='Cosine': raise ValueError('Qdrant collection contract mismatch')
    async def index(self):
        if not self.kb.validated: raise ValueError('KB review/QA not complete')
        if self.kb.embedding_model!=self.model or self.kb.embedding_dim!=self.dim: raise ValueError('KB embedding provenance does not match collection')
        await self.ensure_collection()
        async with httpx.AsyncClient(timeout=90) as embedding_client, httpx.AsyncClient(timeout=60,headers=self.headers) as qdrant_client:
            for offset in range(0,len(self.kb.chunks),8):
                batch=self.kb.chunks[offset:offset+8]
                vectors=await self.vector_batch([chunk.title+'\n'+chunk.text for chunk in batch],embedding_client)
                points=[]
                for chunk,vector in zip(batch,vectors,strict=True):
                    payload=chunk.model_dump(mode='json') | {'kb_version':self.kb.version}
                    points.append({'id':str(uuid5(NAMESPACE_URL,self.kb.version+':'+chunk.id)),'vector':vector,'payload':payload})
                response=await qdrant_client.put(f'{self.url}/collections/{self.collection}/points?wait=true',json={'points':points})
                response.raise_for_status()
    async def rank(self,question):
        if not self.kb.chunks: return []
        if self.kb.embedding_model!=self.model or self.kb.embedding_dim!=self.dim: raise ValueError('KB embedding provenance does not match collection')
        section_chunks=section_list_chunks(question,self.kb.chunks)
        if section_chunks:
            # Exact source-heading matches bind all contiguous items in a list;
            # ordinary questions still follow calibrated top-1 reranking.
            return [(chunk,1.0) for chunk in section_chunks]
        # Expand only unambiguous acronyms explicitly paired with a verified
        # adjacent heading in this KB; ambiguous or undocumented aliases stay put.
        retrieval_question=expand_question(question,self.kb.chunks)
        vector=await self.vector(retrieval_question)
        request={'query':vector,'limit':self.config['candidate_k'],'with_payload':True,'params':{'exact':True},
                 'filter':self.query_filter(question)}
        async with httpx.AsyncClient(timeout=30,headers=self.headers) as client:
            response=await client.post(f'{self.url}/collections/{self.collection}/points/query',json=request)
            response.raise_for_status()
        by_id={chunk.id:chunk for chunk in self.kb.chunks}
        # Return reviewed local canonical chunks, never trust arbitrary vector payload as evidence.
        ranking=[];seen=set()
        for point in response.json()['result']['points']:
            identifier=point['payload'].get('id')
            if identifier in by_id and identifier not in seen:
                seen.add(identifier);ranking.append((by_id[identifier],point['score']))
        if self.config['mode']=='rerank' and ranking:
            ranking=await RerankClient().score(retrieval_question,[chunk for chunk,_ in ranking])
        section_chunks=expand_sections(ranking,self.kb.chunks,self.kb.threshold,question)
        if section_chunks:
            return [(chunk,1.0) for chunk in section_chunks]
        return ranking[:self.config['top_k']]

    async def retrieve(self,question):
        if not self.kb.validated or self.kb.threshold is None or not self.kb.chunks: return []
        return [chunk for chunk,score in await self.rank(question) if score>=self.kb.threshold]
