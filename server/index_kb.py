import asyncio
from app import load_knowledge, ROOT
from vector_store import QdrantKnowledge
import os
from pathlib import Path

if __name__=='__main__':
    kb=load_knowledge(Path(os.environ.get('KB_DIR',ROOT/'data')))
    asyncio.run(QdrantKnowledge(kb).index())
