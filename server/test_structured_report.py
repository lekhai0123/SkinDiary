import json,hashlib
import pytest
from test_structured_chunking import fixtures
from structured_chunking import make_chunks,VERSION
import structured_report

def candidate(tmp_path):
    sources,labels=fixtures();rows,parents,aliases=make_chunks(sources,labels,lambda s:len(s.split()))
    body='\n'.join(json.dumps(c,ensure_ascii=False) for c in rows)
    source_body='\n'.join(json.dumps(c,ensure_ascii=False) for c in sources)
    source_hash=hashlib.sha256(source_body.encode()).hexdigest();digest=hashlib.sha256(body.encode()).hexdigest()
    (tmp_path/'kb.jsonl').write_text(body,encoding='utf-8')
    (tmp_path/'manifest.json').write_text(json.dumps({'chunking':VERSION,'source_kb_hash':source_hash,'kb_sha256':digest,'aliases':aliases}),encoding='utf-8')
    return {'version':'v','source_kb_hash':source_hash,'kb_hash':digest,'threshold':.55,'collection':'test'},source_body,{'kb_sha256':source_hash,'embedding_model':'BAAI/bge-m3','embedding_dim':1024}

def test_derivative_stays_unvalidated_and_checks_source_and_artifact(tmp_path,monkeypatch):
    config,body,manifest=candidate(tmp_path);monkeypatch.setattr(structured_report,'FOLDER',tmp_path)
    kb,retriever=structured_report.snapshot(config,body,manifest)
    assert not kb.validated and retriever.activation==config['kb_hash']
    with pytest.raises(ValueError):structured_report.snapshot(config,body,manifest|{'kb_sha256':'changed'})
    (tmp_path/'kb.jsonl').write_text('tampered',encoding='utf-8')
    with pytest.raises(ValueError):structured_report.snapshot(config,body,manifest)
