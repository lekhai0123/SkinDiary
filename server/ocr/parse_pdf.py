"""Local, draft-only PDF ingestion. No LLM correction or production KB writes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import time
import unicodedata
import gc
import math
import subprocess
import re
from collections import Counter, OrderedDict
from importlib.metadata import version
from datetime import date
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
MODEL = 'BAAI/bge-m3'
REVISION = '5617a9f61b028005a4858fdac845db406aefb181'
PIPELINE_VERSION = 11
MAX_BATCH_PAGES = 8
MAX_PDF_PAGES = 1000
MAX_RENDERED_PIXELS = 40_000_000
OCR_RENDER_SCALE = 300 / 72
MIN_SYSTEM_AVAILABLE_BYTES = 1024**3
MIN_CUDA_FREE_BYTES = 1536*1024**2

class ParserBusyError(RuntimeError):
    """A different document task currently owns the shared ingestion lock."""

class PdfPreflightError(ValueError):
    """A PDF cannot be safely opened or exceeds parser input limits."""

def atomic_json(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json_text(value), encoding='utf-8')
    temporary.replace(path)

def page_batches(pages):
    i = 0
    while i < len(pages):
        j = i + 1
        while j < len(pages) and j-i < MAX_BATCH_PAGES and pages[j]['route'] == pages[i]['route']:
            j += 1
        yield i, j, pages[i]['route']
        i = j

def checkpoint_read(path, key, page_range):
    try:
        record = json.loads(path.read_text(encoding='utf-8'))
        body = record['body']
        digest = hashlib.sha256(json_text(body).encode()).hexdigest()
        if record['sha256'] == digest and body['key'] == key and body['page_range'] == page_range:
            return body
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None

def write_docling_export(parts, output, extraction_key, pages):
    """Assemble the full Docling dump from one verified checkpoint at a time."""
    destination=Path(output)/'docling.json'
    temporary=destination.with_suffix('.json.tmp')
    with temporary.open('w',encoding='utf-8',newline='\n') as stream:
        stream.write('[\n')
        first=True
        for start,end,_ in page_batches(pages):
            part=checkpoint_read(Path(parts)/f'{start+1:04d}-{end:04d}.json',extraction_key,[start+1,end])
            if part is None or 'document' not in part:
                raise ValueError(f'Missing or invalid parser checkpoint for pages {start+1}..{end}.')
            if not first:stream.write(',\n')
            stream.write(json_text(part['document']))
            first=False
        stream.write('\n]\n')
    temporary.replace(destination)

def configure():
    os.environ['PATH'] = str(ROOT / '.env/Library/bin') + os.pathsep + os.environ['PATH']
    os.environ['TESSDATA_PREFIX'] = str(ROOT / 'tessdata')
    os.environ['HF_HOME'] = str(ROOT / 'cache')
    os.environ['OMP_NUM_THREADS'] = '4'
    os.environ['LANGCHAIN_TRACING_V2'] = 'false'
    protect_lossless_jpeg_draft()

def protect_lossless_jpeg_draft():
    """Disable Pillow's JPEG draft scaling only for lossless SOF3 images.

    Pillow through 12.3.0 can overflow a heap row buffer when ``draft()``
    requests scaled output from a lossless SOF3 JPEG. Docling still pins
    Pillow below 13, so keep normal lossy-JPEG draft performance while making
    SOF3 images decode at their declared dimensions in the isolated parser.
    """
    pillow_version = tuple(int(part) for part in version('Pillow').split('.')[:2])
    if pillow_version >= (13, 0):
        return

    from PIL import JpegImagePlugin

    guard = '_datn_sof3_draft_guard'
    marker = JpegImagePlugin.MARKER.get(0xFFC3)
    if marker is None:
        raise RuntimeError('Pillow does not expose the JPEG SOF3 marker handler.')
    name, description, handler = marker
    if not getattr(handler, guard, False):
        def mark_lossless(image, marker_code):
            image._datn_lossless_sof3 = True
            return handler(image, marker_code)
        setattr(mark_lossless, guard, True)
        JpegImagePlugin.MARKER[0xFFC3] = (name, description, mark_lossless)

    draft = JpegImagePlugin.JpegImageFile.draft
    if not getattr(draft, guard, False):
        def safe_draft(image, mode, size):
            if getattr(image, '_datn_lossless_sof3', False):
                return None
            return draft(image, mode, size)
        setattr(safe_draft, guard, True)
        JpegImagePlugin.JpegImageFile.draft = safe_draft

def quality(text):
    bad = sum(c == '\ufffd' or (unicodedata.category(c) == 'Cc' and c not in '\n\r\t') for c in text)
    return {'characters': len(text.strip()), 'bad_characters': bad,
            'suspect_text': bad > 0}

def missing_content_issue(native_text, parsed_text, provenance):
    """Detect substantial loss of existing PDF words; never auto-publish fallback.

    PDF text order may be wrong, especially in diagrams, so recovery is a review
    sidecar rather than an additional chunk or a fabricated linear explanation.
    """
    def words(text):
        return Counter(re.findall(r'[^\W\d_]+', unicodedata.normalize('NFC', text).casefold()))
    source = words(native_text)
    total = sum(source.values())
    if len(native_text.strip()) < 100 or total < 25:
        return None
    found = sum((source & words(parsed_text)).values())
    coverage = found / total
    if coverage >= 0.60:
        return None
    return {'type': 'low_text_coverage', 'blocking': True, 'provenance': provenance,
            'native_word_coverage': round(coverage, 4), 'native_words': total,
            'matched_native_words': found,
            'recovery_for_review': {'text': native_text, 'origin': 'pdf_native_text',
                'structure_verified': False, 'included_in_chunks': False},
            'message': 'Có chữ trong PDF nhưng parser lấy thiếu. Đối chiếu trang gốc; chữ trong sơ đồ chưa xác minh thứ tự/quan hệ.'}

def document_items(doc):
    # Docling defaults to skipping descendants of PictureItem. Diagram labels
    # already recognized by the parser would otherwise vanish from our blocks.
    return doc.iterate_items(traverse_pictures=True)

def inside_picture(item, doc):
    parent = getattr(item, 'parent', None)
    visited = set()
    while parent is not None and parent.cref not in visited:
        visited.add(parent.cref)
        if parent.cref.startswith('#/pictures/'):
            return True
        parent = getattr(parent.resolve(doc), 'parent', None)
    return False

def inspect_page_coverage(path, start, end, blocks, output):
    import pypdfium2 as pdfium
    issues = []
    with pdfium.PdfDocument(str(path)) as pdf:
        for page_no in range(start, end+1):
            page = pdf[page_no-1]; tp = page.get_textpage()
            native = tp.get_text_range(); tp.close()
            parsed = '\n'.join(b['text'] for b in blocks
                               if any(p['page_no'] == page_no for p in b['provenance']))
            width, height = page.get_size()
            provenance = [{'page_no':page_no,'bbox':{'l':0,'t':0,'r':width,'b':height,'coord_origin':'TOPLEFT'}}]
            issue = missing_content_issue(native, parsed, provenance)
            if issue:
                relative = f'review/page-{page_no}.png'
                (Path(output)/'review').mkdir(exist_ok=True)
                page.render(scale=2).to_pil().save(Path(output)/relative)
                issue['recovery_for_review']['original_crop'] = relative
                issues.append(issue)
            page.close()
    return issues

def json_text(value):
    def clean(item):
        if isinstance(item, float) and not math.isfinite(item): return None
        if isinstance(item, dict): return {k: clean(v) for k, v in item.items()}
        if isinstance(item, list): return [clean(v) for v in item]
        return item
    return json.dumps(clean(value), ensure_ascii=False, indent=2, allow_nan=False)

def write_preview(report, output):
    sections = [f"# Bản nháp — {report['status']}\n\nĐối chiếu OCR, bảng và thứ tự đọc với PDF trước khi duyệt."]
    sections.extend(f"<!-- block {b['id']}; pages {','.join(str(p['page_no']) for p in b['provenance'])} -->\n{b['text']}"
                    for b in report['blocks'])
    for issue in report.get('issues', []):
        pages = ', '.join(str(p['page_no']) for p in issue['provenance'])
        if issue['type'] == 'low_text_coverage':
            sections.append(f'## Cần kiểm tra — thiếu chữ trang {pages}\n\n{issue["message"]} Phần phục hồi chưa được đưa vào chunk.')
        else:
            sections.append(f'## Cần kiểm tra — bảng trang {pages}\n\nChưa xác minh cấu trúc bảng; phần phục hồi chưa được đưa vào chunk.')
        recovery = issue.get('recovery_for_review')
        if recovery:
            image = recovery.get('original_crop')
            prefix = f"![Trang gốc]({image.replace(chr(92), '/')})\n\n" if image else ''
            sections.append(prefix+'\n'.join('> '+line for line in recovery['text'].splitlines()))
    (output/'preview.md').write_text('\n\n'.join(sections), encoding='utf-8')

def preflight(path, mode='auto'):
    if mode not in ('auto', 'off', 'force'):
        raise ValueError('Invalid OCR mode')
    import pypdfium2 as pdfium
    pages = []
    try:
        with pdfium.PdfDocument(str(path)) as pdf:
            if len(pdf) == 0:
                raise PdfPreflightError('PDF không có trang.')
            if len(pdf) > MAX_PDF_PAGES:
                raise PdfPreflightError(f'PDF vượt giới hạn {MAX_PDF_PAGES} trang của bản đồ án.')
            for index in range(len(pdf)):
                page = pdf[index]
                width,height=page.get_size()
                if not math.isfinite(width) or not math.isfinite(height) or width<=0 or height<=0:
                    raise PdfPreflightError(f'Trang PDF {index+1} có kích thước không hợp lệ.')
                pixels=math.ceil(width*OCR_RENDER_SCALE)*math.ceil(height*OCR_RENDER_SCALE)
                if pixels>MAX_RENDERED_PIXELS:
                    raise PdfPreflightError(f'Trang PDF {index+1} vượt giới hạn kích thước render an toàn.')
                tp = page.get_textpage()
                text = tp.get_text_range()
                stats = quality(text)
                images = sum(obj.type == 3 for obj in page.get_objects())
                route = 'native'
                if mode == 'force' or (mode == 'auto' and (stats['suspect_text'] or not text.strip())):
                    route = 'full'
                elif mode == 'auto' and images:
                    route = 'hybrid'
                pages.append({'page': index + 1, 'route': route, 'images': images, **stats})
                tp.close()
                page.close()
    except PdfPreflightError:
        raise
    except Exception as exc:
        raise PdfPreflightError('PDF rỗng, hỏng, có mật khẩu hoặc không thể đọc.') from exc
    return pages

def accelerator_device():
    device = os.environ.get('DOCLING_DEVICE', 'auto').lower()
    if device not in ('cpu', 'cuda', 'auto'):
        raise ValueError('DOCLING_DEVICE must be cpu, cuda or auto')
    if device in ('cuda', 'auto'):
        import torch
        if not torch.cuda.is_available():
            if device == 'auto':
                return 'cpu'
            raise RuntimeError('CUDA requested but unavailable in this Python environment')
        if not accelerator_headroom('cuda'):
            if device == 'auto':
                return 'cpu'
            raise RuntimeError('Insufficient RAM/VRAM headroom for CUDA; use DOCLING_DEVICE=auto or cpu')
        if device == 'auto':
            return 'cuda'
    return device

def accelerator_headroom(device):
    """Require RAM and VRAM reserve before creating a GPU parser pipeline."""
    import psutil
    if psutil.virtual_memory().available < MIN_SYSTEM_AVAILABLE_BYTES:
        return False
    if device == 'cuda':
        import torch
        try:
            free, _ = torch.cuda.mem_get_info()
        except (RuntimeError, OSError):
            return False
        return free >= MIN_CUDA_FREE_BYTES
    return True

def make_converter(route, device=None):
    from docling.datamodel.settings import settings as docling_settings
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.backend_options import ThreadedDoclingParseBackendOptions
    from docling.datamodel.pipeline_options import PdfPipelineOptions, TesseractCliOcrOptions, OcrMode
    from docling.datamodel.accelerator_options import AcceleratorOptions, AcceleratorDevice
    from docling.document_converter import DocumentConverter, PdfFormatOption
    docling_settings.debug.profile_pipeline_timings = True
    options = PdfPipelineOptions()
    # DATN consumes text/table blocks and page renders, not embedded PDF image bytes.
    # Keep Pillow away from attacker-controlled JP2 streams extracted from PDFs.
    options.generate_picture_images = False
    options.accelerator_options = AcceleratorOptions(num_threads=4,
        device=AcceleratorDevice(device or accelerator_device()))
    options.do_ocr = route != 'native'
    options.do_table_structure = True
    options.ocr_batch_size = 1
    options.layout_batch_size = 2
    options.table_batch_size = 1
    options.queue_max_size = 4
    options.ocr_options = TesseractCliOcrOptions(
        lang=['vie', 'eng'], scale=300/72, psm=3,
        path=str(ROOT / 'tessdata'), tesseract_cmd=str(ROOT / '.env/Library/bin/tesseract.exe'),
        mode=OcrMode.FULL_PAGE if route == 'full' else OcrMode.PDF_AWARE_LAYOUT_REGIONS)
    backend_options = ThreadedDoclingParseBackendOptions(include_bitmap_images=False)
    return DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(
        pipeline_options=options, backend_options=backend_options)})

class ConverterPool:
    """At most two route pipelines per job; evict when GPU/RAM headroom is low."""
    def __init__(self, device, factory=None, headroom=None, allow_cpu_fallback=False, cpu_headroom=None):
        self.device = device
        self.factory = factory or make_converter
        if factory is None:
            self._factory_accepts_device = True
        else:
            import inspect
            try:
                self._factory_accepts_device = 'device' in inspect.signature(factory).parameters
            except (TypeError, ValueError):
                self._factory_accepts_device = False
        self.headroom = headroom or self._headroom
        self.cpu_headroom = cpu_headroom or (lambda: accelerator_headroom('cpu'))
        self.allow_cpu_fallback = allow_cpu_fallback
        self.fallback_reason = None
        self.items = OrderedDict()

    def _headroom(self):
        return accelerator_headroom(self.device)

    def _release(self):
        gc.collect()
        if self.device == 'cuda':
            import torch
            torch.cuda.empty_cache()

    def fallback_to_cpu(self, reason):
        """Drop CUDA converters when safety requires CPU fallback."""
        if self.device != 'cuda' or not self.allow_cpu_fallback:
            return False
        if not self.cpu_headroom():
            return False
        self.items.clear()
        self._release()
        self.device = 'cpu'
        self.fallback_reason = reason
        return True

    def get(self, route):
        if self.device == 'cuda' and not self.headroom():
            if not self.fallback_to_cpu('headroom'):
                raise RuntimeError('CUDA parser headroom is below the safe reserve; retry with DOCLING_DEVICE=auto or cpu')
        if route in self.items:
            self.items.move_to_end(route)
            if len(self.items) > 1 and not self.headroom():
                self.items.popitem(last=False)
                self._release()
            return self.items[route]
        while self.items and (len(self.items) >= 2 or not self.headroom()):
            self.items.popitem(last=False)
            self._release()
        self.items[route] = (self.factory(route, device=self.device) if self._factory_accepts_device
                             else self.factory(route))
        return self.items[route]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.items.clear()
        self._release()

def is_cuda_out_of_memory(error):
    message = str(error).casefold()
    return (any(marker in message for marker in (
        'cuda out of memory', 'cudaerroroutofmemory', 'cudnn_status_alloc_failed'))
        or ('cuda' in message and 'out of memory' in message))

def convert_batch(pool, route, path, page_range, on_device_change=None):
    """Convert once; auto mode retries a failed CUDA batch once on CPU."""
    try:
        converter = pool.get(route)
        return converter.convert(path, page_range=page_range)
    except RuntimeError as error:
        if pool.device != 'cuda' or not pool.allow_cpu_fallback:
            raise
        # Runtime failures can happen while Docling initializes GPU weights, before
        # CUDA raises a conventional OOM. Retry once on CPU in auto mode, but only
        # when the process still has the parser's minimum RAM reserve.
        reason='cuda_oom' if is_cuda_out_of_memory(error) else 'cuda_pipeline_error'
        error.__traceback__ = None
        converter = None
        if not pool.fallback_to_cpu(reason):
            raise error
        if on_device_change:
            on_device_change(pool.device)
        return pool.get(route).convert(path, page_range=page_range)

def split_blocks(blocks, count_tokens, target=384):
    from langchain_text_splitters import RecursiveCharacterTextSplitter
    if not 32 <= target <= 1024:
        raise ValueError('Token budget must be 32..1024')
    overlap = min(48, target // 8)
    splitter = RecursiveCharacterTextSplitter(chunk_size=target, chunk_overlap=overlap,
        length_function=count_tokens, strip_whitespace=False,
        separators=['\n\n', '\n', '. ', '; ', ' ', ''])
    chunks = []
    for block in blocks:
        previous_start = -1; previous_end = 0; covered_end = 0
        parts = splitter.split_text(block['text'])
        for part_index,text in enumerate(parts):
            # LangChain add_start_index subtracts overlap as characters, even
            # when chunk_overlap uses a token counter. Resolve exact spans with
            # a token-aware overlap bound and monotonic coverage instead.
            start = block['text'].find(text, previous_start+1)
            while start >= 0 and (start+len(text) <= previous_end or
                    (start < previous_end and count_tokens(block['text'][start:previous_end]) > overlap)):
                start = block['text'].find(text, start+1)
            if part_index == len(parts)-1:
                tail = block['text'].rfind(text)
                if tail >= max(start, previous_start) and not block['text'][tail+len(text):].strip():
                    start = tail
            if start < 0 or block['text'][start:start+len(text)] != text:
                raise ValueError(f'Chunk offsets do not match parsed source (block {block["id"]}, part {part_index})')
            if block['text'][covered_end:start].strip():
                raise ValueError(f'Chunking omitted source content (block {block["id"]})')
            chunks.append({'block_id': block['id'], 'text': text, 'start': start,
                'end': start+len(text), 'tokens': count_tokens(text),
                'provenance': block['provenance'], 'label': block['label'],
                'needs_review': block['needs_review'], 'verified': False})
            previous_start = start; previous_end = start+len(text)
            covered_end = max(covered_end, previous_end)
        if block['text'][covered_end:].strip():
            raise ValueError(f'Chunking omitted source tail (block {block["id"]})')
    return chunks

def model_revisions():
    # Record actual locally resolved layout/table model revisions in cache identity.
    return {str(p.relative_to(ROOT / 'cache/hub')): p.read_text().strip()
            for p in sorted((ROOT / 'cache/hub').glob('models--*/refs/*')) if p.is_file()}

def validate_source(source):
    if source is None: return
    if not isinstance(source, dict): raise ValueError('Source metadata must be an object')
    for name in ('tieu_de', 'don_vi_phat_hanh', 'url', 'ngay_truy_cap'):
        if not isinstance(source.get(name), str) or not source[name].strip():
            raise ValueError('Missing source metadata: ' + name)
    url = urlparse(source['url'])
    if url.scheme != 'https' or not url.hostname:
        raise ValueError('Source URL must be HTTPS')
    date.fromisoformat(source['ngay_truy_cap'])
    if not source.get('nam') and not source.get('phien_ban'):
        raise ValueError('Source requires publication year or version')

def recover_table(path, provenance, output, identifier):
    """Remove long grid lines for a review-only OCR sidecar; never invent cells."""
    import pypdfium2 as pdfium
    import cv2
    import numpy as np
    from PIL import Image
    p = provenance[0]; bbox = p['bbox']; scale = 300/72
    with pdfium.PdfDocument(str(path)) as pdf:
        page = pdf[p['page_no']-1]
        width, height = page.get_size()
        image = page.render(scale=scale).to_pil().convert('RGB')
        top, bottom = bbox['t'], bbox['b']
        if bbox['coord_origin'] == 'BOTTOMLEFT': top, bottom = height-top, height-bottom
        bounds = (max(0, int((bbox['l']-4)*scale)), max(0, int((top-4)*scale)),
                  min(image.width, int((bbox['r']+4)*scale)), min(image.height, int((bottom+4)*scale)))
        crop = image.crop(bounds)
        page.close()
    gray = cv2.cvtColor(np.asarray(crop), cv2.COLOR_RGB2GRAY)
    binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)[1]
    horizontal = cv2.morphologyEx(binary, cv2.MORPH_OPEN,
        cv2.getStructuringElement(cv2.MORPH_RECT, (max(30, gray.shape[1]//12),1)))
    vertical = cv2.morphologyEx(binary, cv2.MORPH_OPEN,
        cv2.getStructuringElement(cv2.MORPH_RECT, (1,max(30,gray.shape[0]//6))))
    cleaned = gray.copy(); cleaned[cv2.bitwise_or(horizontal,vertical)>0] = 255
    folder = output/'review'; folder.mkdir(exist_ok=True)
    original_path = folder/f'table-{identifier}-original.png'
    cleaned_path = folder/f'table-{identifier}-cleaned.png'
    crop.save(original_path); Image.fromarray(cleaned).save(cleaned_path)
    result = subprocess.run([str(ROOT/'.env/Library/bin/tesseract.exe'), str(cleaned_path),
        'stdout', '-l', 'vie+eng', '--psm', '6'], capture_output=True, check=True)
    return {'text': result.stdout.decode('utf-8').strip(), 'provenance': provenance,
        'original_crop': str(original_path.relative_to(output)),
        'processed_crop': str(cleaned_path.relative_to(output)),
        'method': 'grid_line_removal_then_tesseract_psm6', 'structure_verified': False,
        'included_in_chunks': False}

def _parse(path, output, mode='auto', source=None, target=384):
    validate_source(source)
    configure()
    path = Path(path).resolve()
    if not path.is_file() or path.suffix.lower() != '.pdf':
        raise ValueError('Expected an existing local PDF')
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    tess = json.loads((ROOT / 'tessdata/manifest.json').read_text(encoding='utf-8-sig'))
    for item in tess['files']:
        if hashlib.sha256((ROOT / 'tessdata' / item['name']).read_bytes()).hexdigest() != item['sha256']:
            raise ValueError('Tesseract language model hash mismatch')
    requested_device = os.environ.get('DOCLING_DEVICE', 'auto').lower()
    settings = {'pipeline': PIPELINE_VERSION, 'accelerator': accelerator_device(),
                'device_policy': requested_device,
                'max_batch_pages': MAX_BATCH_PAGES, 'max_pdf_pages': MAX_PDF_PAGES,
                'max_rendered_pixels': MAX_RENDERED_PIXELS,
                'stage_batches': [1, 2, 1], 'queue_max_size': 4,
                'converter_cache_limit': 2, 'minimum_native_word_coverage': 0.60,
                'docling': version('docling'),
                'splitter': version('langchain-text-splitters'), 'tessdata': tess,
                'core': version('docling-core'), 'models_package': version('docling-ibm-models'),
                'torch': version('torch'), 'models': model_revisions(),
                'mode': mode, 'target': target, 'tokenizer': REVISION, 'source': source}
    extraction_key = hashlib.sha256(json.dumps([sha, settings], sort_keys=True).encode()).hexdigest()
    settings['chunker_revision'] = 3
    key = hashlib.sha256(json.dumps([sha, settings], sort_keys=True).encode()).hexdigest()
    output = Path(output); output.mkdir(parents=True, exist_ok=True)
    cached = output / 'document.json'
    if cached.exists():
        old = json.loads(cached.read_text(encoding='utf-8'))
        if old.get('cache_key') == key and (output/'docling.json').exists():
            write_preview(old, output)
            return old, True
    start = time.perf_counter()
    pages = preflight(path, mode)
    if __package__:
        from .progress import ParseProgress
    else:
        from progress import ParseProgress
    progress = ParseProgress(pages, sha, settings['accelerator'], started=start, max_batch_pages=MAX_BATCH_PAGES)
    blocks = []; confidence = []; issues = []
    parts = output/'parts'; parts.mkdir(exist_ok=True)
    with ConverterPool(settings['accelerator'], allow_cpu_fallback=requested_device == 'auto') as pool:
        for i, j, route in page_batches(pages):
            atomic_json(output/'progress.json', progress.snapshot(i, current_range=[i+1,j]))
            part_path = parts/f'{i+1:04d}-{j:04d}.json'
            saved = checkpoint_read(part_path, extraction_key, [i+1,j])
            if saved:
                for block in saved['blocks']:
                    block['id'] = len(blocks); blocks.append(block)
                issues.extend(saved['issues']); confidence.append(saved['confidence'])
                atomic_json(output/'progress.json', progress.snapshot(j, current_range=[i+1,j]))
                continue
            block_start = len(blocks); issue_start = len(issues)
            batch_start = time.perf_counter()
            def on_device_change(device):
                progress.device = device
                atomic_json(output/'progress.json', progress.snapshot(i, current_range=[i+1,j]))
            result = convert_batch(pool, route, path, (i+1,j), on_device_change=on_device_change)
            progress.device = pool.device
            if result.status.value != 'success':
                raise RuntimeError(f'Conversion failed on pages {i+1}..{j}: {result.status}')
            doc = result.document
            exported_document=doc.export_to_dict()
            confidence.append({'page_range': [i+1, j], 'route': route,
                'accelerator': pool.device,
                'fallback_reason': pool.fallback_reason,
                'metrics': result.confidence.model_dump(mode='json'),
                'wall_seconds': round(time.perf_counter()-batch_start, 3),
                'timings': {name: {'total_seconds': round(sum(timing.times), 3), 'count':len(timing.times)}
                            for name,timing in result.timings.items()}})
            for item, _ in document_items(doc):
                label = item.label.value
                text = getattr(item, 'text', '')
                if label == 'table': text = item.export_to_markdown(doc=doc)
                if label == 'table' and not text.strip():
                    provenance = [p.model_dump(mode='json') for p in item.prov]
                    issue = {'type': 'empty_table', 'blocking': True, 'provenance': provenance}
                    if route != 'native' and provenance:
                        try: issue['recovery_for_review'] = recover_table(path, provenance, output, len(issues))
                        except (OSError, subprocess.SubprocessError, ValueError) as exc:
                            issue['recovery_error'] = str(exc)
                    issues.append(issue)
                if not text.strip(): continue
                provenance = [p.model_dump(mode='json') for p in item.prov]
                if not provenance: raise ValueError('Extracted text lacks page provenance')
                blocks.append({'id': len(blocks), 'label': label, 'text': text,
                    'provenance': provenance, 'route': route,
                    'inside_picture': inside_picture(item, doc),
                    'needs_review': route != 'native' or label == 'table' or inside_picture(item, doc) or quality(text)['suspect_text']})
            if route != 'full':
                issues.extend(inspect_page_coverage(path, i+1, j, blocks[block_start:], output))
            confidence[-1]['batch_wall_seconds'] = round(time.perf_counter()-batch_start, 3)
            body = {'key': extraction_key, 'page_range': [i+1,j], 'blocks': blocks[block_start:],
                'issues': issues[issue_start:], 'document': exported_document, 'confidence': confidence[-1]}
            atomic_json(part_path, {'body': body, 'sha256': hashlib.sha256(json_text(body).encode()).hexdigest()})
            del doc, result, body, exported_document
            gc.collect()
            batch_seconds = time.perf_counter()-batch_start
            progress.observe(route, j-i, batch_seconds)
            atomic_json(output/'progress.json', progress.snapshot(j, current_range=[i+1,j],
                route=route, last_batch_seconds=round(batch_seconds,3)))
    atomic_json(output/'progress.json', progress.snapshot(len(pages), phase='chunking'))
    from transformers import AutoTokenizer
    # Existing pinned embedding tokenizer; never silently choose a new revision.
    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION, local_files_only=True,
        cache_dir=str(ROOT.parent / 'embedding/cache/hub'))
    chunks = split_blocks(blocks, lambda s: len(tokenizer.encode(s)), target)
    settings['models'] = model_revisions()
    key = hashlib.sha256(json.dumps([sha, settings], sort_keys=True).encode()).hexdigest()
    found_pages = {p['page_no'] for b in blocks for p in b['provenance']}
    empty_pages = [p['page'] for p in pages if p['page'] not in found_pages]
    report = {'cache_key': key, 'sha256': sha, 'settings': settings, 'source': source,
        'status': 'needs_review' if issues or empty_pages else 'draft',
        'issues': issues, 'pages': pages, 'blocks': blocks, 'chunks': chunks,
        'confidence': confidence, 'empty_pages_requiring_review': empty_pages,
        'seconds': round(time.perf_counter()-start, 3),
        'warnings': ['OCR/table output requires comparison with source before publication.',
                     'Routing heuristics cannot detect every malformed text layer.']}
    write_docling_export(parts,output,extraction_key,pages)
    write_preview(report, output)
    # The cache marker is committed last, so a failed preview write cannot look complete.
    temporary = cached.with_suffix('.tmp')
    temporary.write_text(json_text(report), encoding='utf-8')
    temporary.replace(cached)
    atomic_json(output/'progress.json', progress.snapshot(len(pages), phase='complete'))
    return report, False

def text_blocks(page_texts):
    """Turn raw PDF text lines into paragraph and heading blocks, without layout models."""
    blocks = []; lines = []

    def add(label, text, page_no, box):
        blocks.append({'id': len(blocks), 'label': label, 'text': text,
            'provenance': [{'page_no': page_no, 'bbox': box, 'charspan': [0, len(text)]}],
            'route': 'native', 'inside_picture': False,
            'needs_review': quality(text)['suspect_text']})

    for page_no, (text, width, height) in enumerate(page_texts, 1):
        box = {'l': 0, 't': 0, 'r': width, 'b': height, 'coord_origin': 'TOPLEFT'}
        def flush():
            if lines:
                add('text', ' '.join(lines), page_no, box)
                lines.clear()
        for line in unicodedata.normalize('NFC', text).splitlines():
            line = ' '.join(line.split())
            if not line or line.isdigit():
                continue
            numbered = re.match(r'(\d+(\.\d+)*\.?|[IVX]+\.) ', line)
            if len(line) < 100 and not line.endswith(('.', ';', ',')) and (line.isupper() or numbered):
                flush()
                add('section_header', line, page_no, box)
                continue
            if re.match(r'([-+•*]|[a-zđ]\)) ', line):
                flush()
            lines.append(line)
            if line.endswith(('.', ':', '?', '!')):
                flush()
        flush()
    return blocks

def _parse_fast(path, output, source=None, target=384):
    """Read only the PDF's own text layer: no Docling, OCR, tables or GPU."""
    validate_source(source)
    import pypdfium2 as pdfium
    from tokenizers import Tokenizer
    start = time.perf_counter()
    path = Path(path).resolve()
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    pages = preflight(path, 'off')
    page_texts = []
    with pdfium.PdfDocument(str(path)) as pdf:
        for index in range(len(pdf)):
            page = pdf[index]; tp = page.get_textpage()
            page_texts.append((tp.get_text_range(), *page.get_size()))
            tp.close(); page.close()
    blocks = text_blocks(page_texts)
    tokenizer = Tokenizer.from_file(str(ROOT.parent / 'embedding/cache/hub/models--BAAI--bge-m3/snapshots'
                                        / REVISION / 'tokenizer.json'))
    chunks = split_blocks(blocks, lambda s: len(tokenizer.encode(s).ids), target)
    settings = {'pipeline': PIPELINE_VERSION, 'mode': 'fast', 'accelerator': 'cpu',
                'target': target, 'tokenizer': REVISION, 'source': source}
    found_pages = {p['page_no'] for b in blocks for p in b['provenance']}
    empty_pages = [p['page'] for p in pages if p['page'] not in found_pages]
    report = {'cache_key': hashlib.sha256(json.dumps([sha, settings], sort_keys=True).encode()).hexdigest(),
        'sha256': sha, 'settings': settings, 'source': source,
        'status': 'needs_review' if empty_pages else 'draft',
        'issues': [], 'pages': pages, 'blocks': blocks, 'chunks': chunks,
        'confidence': [], 'empty_pages_requiring_review': empty_pages,
        'seconds': round(time.perf_counter()-start, 3),
        'warnings': ['Fast mode reads the text layer only; tables, images and reading order are not analysed.']}
    output = Path(output); output.mkdir(parents=True, exist_ok=True)
    write_preview(report, output)
    atomic_json(output/'document.json', report)
    return report, False

def parse(path, output, mode='auto', source=None, target=384):
    from filelock import FileLock, Timeout
    (ROOT / 'cache').mkdir(exist_ok=True)
    try:
        with FileLock(str(ROOT / 'cache/ingestion.lock'), timeout=0):
            if mode == 'fast':
                return _parse_fast(path, output, source, target)
            return _parse(path, output, mode, source, target)
    except Timeout as exc:
        raise ParserBusyError('Another PDF/OCR job is running. Retry after it finishes.') from exc

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('pdf', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--mode', choices=['auto', 'off', 'force', 'fast'], default='auto')
    parser.add_argument('--metadata', type=Path, help='Official source title, issuer, URL, version/year')
    parser.add_argument('--tokens', type=int, default=384)
    args = parser.parse_args()
    source = json.loads(args.metadata.read_text(encoding='utf-8-sig')) if args.metadata else None
    result, hit = parse(args.pdf, args.output, args.mode, source, args.tokens)
    print(json.dumps({'cached': hit, 'pages': len(result['pages']), 'chunks': len(result['chunks']),
        'status': result['status'], 'blocking_issues': len(result['issues']),
        'seconds': result['seconds'], 'output': str(args.output)}, ensure_ascii=False))
