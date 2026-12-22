"""Demo shortcut: one click puts a parsed PDF into the app's preview knowledge.

One JSONL file per document, next to the report index. It skips the QA/publish
pipeline on purpose and never touches the production knowledge base.
"""
import hashlib
import json
import re
from datetime import date
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import httpx

ROOT = Path(__file__).resolve().parent
FOLDER = ROOT / 'infra/runtime/demo-kb'
CONFIG = ROOT / 'infra/runtime/report-rag.json'
WATERMARK = re.compile(r'syt_\S+(?:[ _][^\n]{0,40})?\d{2}/\d{2}/\d{4}[ \d:]*')
RUNNING_HEAD = 'HƯỚNG DẪN CHẨN ĐOÁN VÀ ĐIỀU TRỊ MỘT SỐ BỆNH TRUYỀN NHIỄM'


def point_id(version, chunk_id):
    return str(uuid5(NAMESPACE_URL, version + ':' + chunk_id))


def group_blocks(blocks, limit=1100):
    """Join parser blocks under their heading; returns (topic, text, pages)."""
    groups, topic, heading, texts, pages = [], '', '', [], set()

    def flush():
        body = '\n'.join(texts)
        if len(body) >= 80:
            groups.append((topic, (heading + '\n' + body if heading else body)[:4000], sorted(pages)))
        texts.clear()
        pages.clear()

    for block in blocks:
        if block.get('label') in ('page_header', 'page_footer'):
            continue
        text = WATERMARK.sub('', block.get('text', '')).replace(RUNNING_HEAD, '').strip()
        if not text or text.isdigit():
            continue
        if block.get('label') == 'section_header':
            flush()
            heading = text
            if re.match(r'(BỆNH|NHIỄM)\b', text) and text == text.upper():
                topic = text
            continue
        if texts and sum(map(len, texts)) + len(text) > limit:
            flush()
        texts.append(text[:2500])
        pages.update(p['page_no'] for p in block.get('provenance', []) if 'page_no' in p)
    flush()
    return groups


def build_chunks(job, reviewer):
    source, identifier = job['thong_tin_nguon'], str(job['ma_tac_vu'])
    chunks = []
    # Recovered pages are appended at the end of the report; put them back in page order.
    parsed = sorted((c for c in (job['ket_qua'] or {}).get('chunks', []) if not c.get('excluded')),
                    key=lambda c: min((p.get('page_no', 0) for p in c.get('provenance', [])), default=0))
    for index, (topic, text, pages) in enumerate(group_blocks(parsed)):
        title = source['tieu_de'] + (f' — {topic}' if topic else '')
        chunks.append({
            'id': f'demo-{identifier}-{index}', 'title': title, 'text': text, 'section': 'general',
            'source_url': source['url'], 'verified': True, 'reviewed_by': reviewer,
            'reviewed_on': date.today().isoformat(), 'ma_tai_lieu': f'demo-{identifier}',
            'ngay_truy_cap': source.get('ngay_truy_cap'), 'publisher': source.get('don_vi_phat_hanh'),
            'publication_year': source.get('nam'), 'document_version': source.get('phien_ban'),
            'pages': pages, 'provenance': {'parent_id': f'demo-{identifier}-{index}', 'demo': True},
        })
    return chunks


def path_of(identifier):
    return FOLDER / f'{identifier}.jsonl'


def is_published(identifier):
    return path_of(identifier).exists()


def extra_rows():
    if not FOLDER.exists():
        return []
    return [json.loads(line) for file in sorted(FOLDER.glob('*.jsonl'))
            for line in file.read_text(encoding='utf-8').splitlines()]


def extend(kb, retriever):
    """Add demo documents to a freshly built preview snapshot."""
    rows = extra_rows()
    if rows:
        from app import Chunk
        kb.chunks = list(kb.chunks) + [Chunk.model_validate(row) for row in rows]
        digest = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
        retriever.activation = f'{retriever.activation}+{digest[:16]}'
    return kb, retriever


async def publish(job, reviewer):
    from vector_store import QdrantKnowledge
    from types import SimpleNamespace
    config = json.loads(CONFIG.read_text(encoding='utf-8'))
    chunks = build_chunks(job, reviewer)
    if not chunks:
        raise ValueError('Tài liệu không có đoạn chữ đủ dài để đưa vào app.')
    store = QdrantKnowledge(SimpleNamespace(version=config['version'], retrieval_config=None))
    store.collection = config['collection']
    file = path_of(job['ma_tac_vu'])
    previous = [json.loads(line)['id'] for line in file.read_text(encoding='utf-8').splitlines()] if file.exists() else []
    stale = [point_id(config['version'], i) for i in set(previous) - {c['id'] for c in chunks}]
    async with httpx.AsyncClient(timeout=180) as embedding, httpx.AsyncClient(timeout=60, headers=store.headers) as qdrant:
        for offset in range(0, len(chunks), 8):
            batch = chunks[offset:offset + 8]
            vectors = await store.vector_batch([c['title'] + '\n' + c['text'] for c in batch], embedding)
            points = [{'id': point_id(config['version'], c['id']), 'vector': v,
                       'payload': c | {'kb_version': config['version']}} for c, v in zip(batch, vectors)]
            response = await qdrant.put(f"{store.url}/collections/{store.collection}/points?wait=true",
                                        json={'points': points})
            response.raise_for_status()
        if stale:
            response = await qdrant.post(f"{store.url}/collections/{store.collection}/points/delete?wait=true",
                                         json={'points': stale})
            response.raise_for_status()
    FOLDER.mkdir(parents=True, exist_ok=True)
    temporary = path_of(job['ma_tac_vu']).with_suffix('.tmp')
    temporary.write_text('\n'.join(json.dumps(c, ensure_ascii=False) for c in chunks), encoding='utf-8')
    temporary.replace(path_of(job['ma_tac_vu']))
    return len(chunks)


async def remove(identifier):
    from vector_store import QdrantKnowledge
    from types import SimpleNamespace
    file = path_of(identifier)
    if not file.exists():
        return 0
    config = json.loads(CONFIG.read_text(encoding='utf-8'))
    ids = [point_id(config['version'], json.loads(line)['id'])
           for line in file.read_text(encoding='utf-8').splitlines()]
    store = QdrantKnowledge(SimpleNamespace(version=config['version'], retrieval_config=None))
    file.unlink()
    async with httpx.AsyncClient(timeout=60, headers=store.headers) as qdrant:
        response = await qdrant.post(f"{store.url}/collections/{config['collection']}/points/delete?wait=true",
                                     json={'points': ids})
        response.raise_for_status()
    return len(ids)
