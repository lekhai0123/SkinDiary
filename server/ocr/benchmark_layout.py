"""Table/two-column fixture; reports extraction, not clinical correctness."""
import json
from pathlib import Path
from parse_pdf import parse
ROOT = Path(__file__).resolve().parent

if __name__ == '__main__':
    import pypdfium2 as pdfium
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    folder = ROOT / 'fixtures'
    folder.mkdir(exist_ok=True)
    pdfmetrics.registerFont(TTFont('VN', 'C:/Windows/Fonts/arial.ttf'))
    pdf = folder / 'layout-native.pdf'
    c = canvas.Canvas(str(pdf), pagesize=(595,842))
    c.setFont('VN', 18); c.drawString(36,800,'BỐ CỤC KIỂM THỬ — DỮ LIỆU GIẢ')
    c.setFont('VN', 12)
    lines = [['Cột trái: nội dung thứ nhất.', 'Cột trái: nội dung thứ hai.', 'Cột trái: nội dung thứ ba.'],
             ['Cột phải: thông tin bổ sung.', 'Cột phải: phần tiếp theo.', 'Cột phải: phần kết thúc.']]
    for column, rows in enumerate(lines):
        for row, text in enumerate(rows): c.drawString(36+column*280,750-row*24,text)
    table = [['Mã mẫu','Giá trị','Đơn vị'], ['A01','0,5','mg'], ['A02','12,75','mm'], ['A03','38','°C']]
    c.setFont('VN',14)
    for row, cells in enumerate(table):
        for col, text in enumerate(cells):
            c.rect(36+col*165,510-row*40,165,40)
            c.drawString(46+col*165,523-row*40,text)
    c.save()
    with pdfium.PdfDocument(str(pdf)) as src:
        src[0].render(scale=300/72).to_pil().save(folder/'layout-scan.png')
    c = canvas.Canvas(str(folder/'layout-scan.pdf'), pagesize=(595,842))
    c.drawImage(str(folder/'layout-scan.png'),0,0,595,842); c.save()
    joined = pdfium.PdfDocument.new()
    for name in ('layout-native','layout-scan'):
        with pdfium.PdfDocument(str(folder/f'{name}.pdf')) as src: joined.import_pages(src)
    joined.save(str(folder/'layout.pdf')); joined.close()
    report, _ = parse(folder/'layout.pdf', ROOT/'output/layout')
    checks = []
    for page in (1,2):
        blocks = [b for b in report['blocks'] if any(p['page_no']==page for p in b['provenance'])]
        text = '\n'.join(b['text'] for b in blocks)
        positions = [text.find(s) for rows in lines for s in rows]
        checks.append({'page':page, 'tables_detected':sum(b['label']=='table' for b in blocks),
            'critical_cells_exact':{s:s in text for s in ('A01','0,5','mg','A02','12,75','mm','A03','38','°C')},
            'columns_exact_and_in_order': all(n>=0 for n in positions) and positions==sorted(positions),
            'text':text})
    result = {'type':'synthetic_layout_smoke_test', 'seconds':report['seconds'], 'checks':checks,
        'status':report['status'], 'issues':report['issues'],
        'note':'Token presence does not prove correct cell association. Inspect table structure against PDF.'}
    for issue in report['issues']:
        assert issue['blocking'] is True
        recovery = issue.get('recovery_for_review')
        if recovery:
            assert recovery['included_in_chunks'] is False and recovery['structure_verified'] is False
    (ROOT/'benchmark-layout-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))
