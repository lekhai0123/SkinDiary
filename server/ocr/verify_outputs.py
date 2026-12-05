"""Check already parsed fixtures and review artifacts without rerunning models."""
import json
from pathlib import Path
from parse_pdf import parse
ROOT = Path(__file__).resolve().parent

if __name__ == '__main__':
    simple, hit = parse(ROOT/'fixtures/routes.pdf', ROOT/'output/benchmark')
    assert hit
    assert [p['route'] for p in simple['pages']] == ['native','full','hybrid']
    assert not simple['issues']
    layout, hit = parse(ROOT/'fixtures/layout.pdf', ROOT/'output/layout')
    assert hit and layout['status'] == 'needs_review'
    issue = next(i for i in layout['issues'] if i['type']=='empty_table')
    assert issue['blocking'] and issue['provenance'][0]['page_no']==2
    recovery = issue['recovery_for_review']
    assert not recovery['structure_verified'] and not recovery['included_in_chunks']
    assert all(s in recovery['text'] for s in ('A01','0,5','mg','A02','12,75','mm','A03','38','°C'))
    assert (ROOT/'output/layout'/recovery['original_crop']).exists()
    assert 'bảng trang 2' in (ROOT/'output/layout/preview.md').read_text(encoding='utf-8')
    for name in ('benchmark','layout'):
        for filename in ('document.json','docling.json'):
            def invalid(value): raise ValueError('Non-standard JSON constant: '+value)
            json.loads((ROOT/'output'/name/filename).read_text(encoding='utf-8'), parse_constant=invalid)
    print('PASS: routing, cache, provenance, table recovery gate, preview warning, strict JSON')
