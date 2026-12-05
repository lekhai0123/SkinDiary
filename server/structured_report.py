"""Isolated, source-checked report derivative; never activates production KB."""
import hashlib,json,re
from pathlib import Path
from vector_store import QdrantKnowledge
from structured_chunking import validate_derived,VERSION

ROOT=Path(__file__).resolve().parent
FOLDER=ROOT/'infra/runtime/rechunk-v1'

class StructuredRetriever(QdrantKnowledge):
    def __init__(self,kb,aliases):
        super().__init__(kb);self.aliases=aliases
        self.scopes={c.provenance.get('disease') for c in kb.chunks if c.provenance and c.provenance.get('disease')}
    def scope(self,question):
        names={name for alias,name in self.aliases.items() if re.search(r'(?<!\w)'+re.escape(alias)+r'(?!\w)',question,re.I) or name.casefold() in question.casefold()}
        names.update(name for name in self.scopes if name.split('(')[0].strip().casefold() in question.casefold())
        return next(iter(names)) if len(names)==1 else None
    def query_filter(self,question):
        filters=super().query_filter(question);scope=self.scope(question)
        if scope:filters['must'].append({'key':'provenance.disease','match':{'value':scope}})
        return filters
    async def rank(self,question):
        query=re.sub(r'(?<!\w)[A-Za-z]{2,8}(?!\w)',lambda m:self.aliases.get(m.group().upper(),m.group()),question)
        return await super().rank(query)
    async def retrieve(self,question):
        ranked=[c for c,s in await self.rank(question) if s>=self.kb.threshold]
        # Supplement a winning section with bounded siblings, retaining each
        # child's canonical evidence and avoiding unrelated parent sections.
        result=[];seen=set()
        for c in ranked:
            siblings=[s for s in self.kb.chunks if s.provenance['parent_id']==c.provenance['parent_id']]
            for child in [c]+siblings[:2]:
                if child.id not in seen and len(result)<6:result.append(child);seen.add(child.id)
        return result

def snapshot(config,source_body,source_manifest):
    from app import Knowledge,Chunk
    manifest=json.loads((FOLDER/'manifest.json').read_text(encoding='utf-8'))
    body=(FOLDER/'kb.jsonl').read_text(encoding='utf-8')
    if manifest['chunking']!=VERSION or manifest['source_kb_hash']!=source_manifest['kb_sha256'] or config['source_kb_hash']!=source_manifest['kb_sha256']:
        raise ValueError('Reviewed source changed; rebuild derived chunks.')
    if hashlib.sha256(body.encode()).hexdigest()!=config['kb_hash'] or manifest['kb_sha256']!=config['kb_hash']:
        raise ValueError('Derived artifact changed.')
    rows=[json.loads(line) for line in body.splitlines()];sources=[json.loads(line) for line in source_body.splitlines()]
    validate_derived(rows,sources)
    kb=Knowledge([Chunk.model_validate(c) for c in rows],config['version'],False,config['threshold'],source_manifest['embedding_model'],source_manifest['embedding_dim'])
    retriever=StructuredRetriever(kb,manifest['aliases']);retriever.collection=config['collection'];retriever.activation=config['kb_hash']
    return kb,retriever
