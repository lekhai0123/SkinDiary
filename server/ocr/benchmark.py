"""Synthetic engineering fixtures, NOT medical knowledge or clinical guidance."""
import json
from pathlib import Path
import re
import unicodedata
from parse_pdf import parse

ROOT = Path(__file__).resolve().parent
TEXT = ['KIỂM THỬ TRÍCH XUẤT TÀI LIỆU',
        'Đây là dữ liệu giả lập, không phải hướng dẫn y khoa.',
        'Không tự ý thay đổi thông tin trong tài liệu nguồn.',
        'Mẫu số: 0,5 mg; 12,75 mm; 38 °C; 2026.',
        'Giữ nguyên tiếng Việt: ngứa, đỏ, tổn thương, theo dõi.']

def fixtures(folder):
    import pypdfium2 as pdfium
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    pdfmetrics.registerFont(TTFont('VN', 'C:/Windows/Fonts/arial.ttf'))
    folder.mkdir(parents=True, exist_ok=True)
    native = folder / 'native.pdf'
    c = canvas.Canvas(str(native), pagesize=(595, 842))
    c.setFont('VN', 16)
    for i, line in enumerate(TEXT): c.drawString(36, 780-i*36, line)
    c.save()
    with pdfium.PdfDocument(str(native)) as doc:
        image = doc[0].render(scale=300/72).to_pil()
        image.save(folder / 'scan.png')
    c = canvas.Canvas(str(folder / 'scan.pdf'), pagesize=(595,842))
    c.drawImage(str(folder / 'scan.png'), 0, 0, 595, 842)
    c.save()
    c = canvas.Canvas(str(folder / 'mixed.pdf'), pagesize=(595,842))
    c.setFont('VN', 16)
    c.drawString(36, 800, 'TRANG HỖN HỢP')
    c.drawImage(str(folder / 'scan.png'), 0, 0, 595, 760)
    c.save()
    joined = pdfium.PdfDocument.new()
    for name in ('native', 'scan', 'mixed'):
        with pdfium.PdfDocument(str(folder / f'{name}.pdf')) as src: joined.import_pages(src)
    joined.save(str(folder / 'routes.pdf'))
    joined.close()
    return folder / 'routes.pdf'

def normalize(text):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFC', text)).strip()

def evaluate(report):
    from rapidfuzz.distance import Levenshtein
    scores = []
    for page in report['pages']:
        actual = '\n'.join(b['text'] for b in report['blocks']
            if any(p['page_no'] == page['page'] for p in b['provenance']))
        expected = ('TRANG HỖN HỢP\n' if page['page'] == 3 else '') + '\n'.join(TEXT)
        a, e = normalize(actual), normalize(expected)
        scores.append({'page': page['page'], 'route': page['route'],
            'cer': round(Levenshtein.distance(e, a)/len(e), 4),
            'wer': round(Levenshtein.distance(e.split(), a.split())/len(e.split()), 4),
            'critical_exact': {s: s in actual for s in ['Không', '0,5 mg', '12,75 mm', '38 °C', '2026']},
            'actual': actual})
    return {'type': 'synthetic_smoke_test_not_clinical_validation', 'scores': scores,
        'seconds': report['seconds'], 'engine': 'Tesseract tessdata_best vie+eng'}

if __name__ == '__main__':
    folder = ROOT / 'fixtures'
    pdf = fixtures(folder)
    report, _ = parse(pdf, ROOT / 'output/benchmark')
    scores = evaluate(report)
    cached, hit = parse(pdf, ROOT / 'output/benchmark')
    assert hit and cached['cache_key'] == report['cache_key'], 'Cache reuse failed'
    assert [p['route'] for p in report['pages']] == ['native', 'full', 'hybrid']
    assert all(any(p['page_no'] == n for b in report['blocks'] for p in b['provenance']) for n in (1,2,3)), 'Original page numbers lost'
    assert all(c['tokens'] <= 384 and c['verified'] is False for c in report['chunks'])
    scores['cache_reuse_passed'] = hit
    scores['provenance_and_budget_passed'] = True
    (ROOT / 'benchmark-result.json').write_text(json.dumps(scores, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(scores, ensure_ascii=False, indent=2))
