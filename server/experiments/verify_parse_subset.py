"""Real parser smoke test on selected original page ranges, isolated artifacts only.

The page-batch selector is replaced ONLY in this process. The original PDF and
canonical stored report are untouched. Unselected pages intentionally show up as
missing; this artifact must not be used as a complete KB candidate.
"""
import os,sys,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
os.environ['DOCLING_DEVICE']='cuda';os.environ['HF_HUB_OFFLINE']='1'
import ocr.parse_pdf as parser
parser.page_batches=lambda pages:iter([(10,11,'native'),(63,64,'hybrid'),(314,316,'native')])
folder=ROOT/('experiments/parse-subset-fresh-2026-10-12' if '--fresh' in sys.argv else 'experiments/parse-subset-2026-10-12')
try:
    report,hit=parser.parse(ROOT/'infra/runtime/admin-documents/62b05c77-21ae-4ff1-8f12-3886d83a2a9a/source.pdf',folder)
except Exception:
    import traceback
    folder.mkdir(exist_ok=True)
    (folder/'failure.txt').write_text(traceback.format_exc(),encoding='utf-8')
    raise
selected={11,64,315,316}
by_id={b['id']:b for b in report['blocks']}
for chunk in report['chunks']:
    assert chunk['text']==by_id[chunk['block_id']]['text'][chunk['start']:chunk['end']]
    assert chunk['tokens']<=384
    assert not chunk['verified']
    assert {p['page_no'] for p in chunk['provenance']}<=selected
diagram=[b for b in report['blocks'] if any(p['page_no']==64 for p in b['provenance'])]
assert len(diagram)>=12
assert all(b['needs_review'] for b in diagram if b.get('inside_picture'))
assert any('Bệnh nhân đang điều trị ENL' in b['text'] for b in diagram)
assert not any(i['type']=='low_text_coverage' and any(p['page_no']==64 for p in i['provenance']) for i in report['issues'])
verification={'purpose':'subset smoke test, NOT a complete document or KB candidate','selected_pages':sorted(selected),
              'cached':hit,'blocks':len(report['blocks']),'chunks':len(report['chunks']),
              'page64_blocks':len(diagram),'page64_characters':sum(len(b['text']) for b in diagram),
              'exact_chunk_offsets':True,'all_chunks_unverified':True,'pipeline':report['settings']['pipeline'],
              'timings':report['confidence'],'issues_on_selected_pages':report['issues']}
(folder/'verification.json').write_text(json.dumps(verification,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in verification.items() if k not in ('timings','issues_on_selected_pages')},ensure_ascii=False),flush=True)
