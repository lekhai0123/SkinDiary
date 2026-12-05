"""Candidate-only benchmark. Does not modify Docling output or medical KB."""
import hashlib
import json
import os
from pathlib import Path
import time
from importlib.metadata import version
from benchmark import TEXT, normalize

ROOT = Path(__file__).resolve().parent
os.environ['PADDLE_PDX_CACHE_HOME'] = str(ROOT / 'paddle-cache')
os.environ['OMP_NUM_THREADS'] = '4'

def main():
    from paddleocr import PaddleOCR
    from rapidfuzz.distance import Levenshtein
    start = time.perf_counter()
    ocr = PaddleOCR(
        text_detection_model_name='PP-OCRv5_mobile_det',
        text_recognition_model_name='latin_PP-OCRv5_mobile_rec',
        use_doc_orientation_classify=False, use_doc_unwarping=False,
        use_textline_orientation=False, device='cpu', cpu_threads=4, enable_mkldnn=False)
    initialized = time.perf_counter()
    rows = []
    for res in ocr.predict(str(ROOT / 'fixtures/scan.png')):
        data = res.json['res']
        rows.extend({'text': text, 'confidence': score, 'bbox': bbox}
            for text, score, bbox in zip(data['rec_texts'], data['rec_scores'], data['rec_boxes']))
    actual = '\n'.join(row['text'] for row in rows)
    a, e = normalize(actual), normalize('\n'.join(TEXT))
    models = {str(p.relative_to(ROOT / 'paddle-cache')): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (ROOT / 'paddle-cache').rglob('*') if p.is_file() and p.suffix in ('.json', '.yml', '.pdiparams')}
    result = {'type': 'synthetic_candidate_benchmark_not_clinical_validation',
        'engine': 'PaddleOCR PP-OCRv5 mobile detection + Latin mobile recognition',
        'paddleocr': version('paddleocr'), 'paddlepaddle': version('paddlepaddle'),
        'initialization_seconds': round(initialized-start, 3),
        'inference_seconds': round(time.perf_counter()-initialized, 3),
        'cer': round(Levenshtein.distance(e,a)/len(e),4),
        'wer': round(Levenshtein.distance(e.split(),a.split())/len(e.split()),4),
        'critical_exact': {s: s in actual for s in ['Không', '0,5 mg', '12,75 mm', '38 °C', '2026']},
        'actual': actual, 'rows': rows, 'model_hashes': models,
        'latency_note': 'OCR image inference only; not comparable to full Docling layout/table parsing time.'}
    (ROOT / 'benchmark-paddle-result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ('rows','model_hashes')}, ensure_ascii=False, indent=2))

if __name__ == '__main__':
    from filelock import FileLock
    (ROOT / 'cache').mkdir(exist_ok=True)
    with FileLock(str(ROOT / 'cache/ingestion.lock'), timeout=0):
        main()
