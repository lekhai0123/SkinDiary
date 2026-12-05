import pytest
import json
from parse_pdf import preflight, split_blocks, quality, validate_source, parse, ROOT, json_text, write_preview
from benchmark import fixtures

def test_page_batches_bound_memory_and_preserve_routes():
    from parse_pdf import page_batches
    pages = [{'route': 'native'}]*19 + [{'route': 'hybrid'}]*3
    batches = list(page_batches(pages))
    assert batches == [(0,8,'native'),(8,16,'native'),(16,19,'native'),(19,22,'hybrid')]
    assert [n for i,j,_ in batches for n in range(i,j)] == list(range(22))

def test_docling_never_decodes_embedded_pdf_bitmap_bytes():
    from parse_pdf import make_converter
    from docling.datamodel.base_models import InputFormat

    converter = make_converter('hybrid', device='cpu')
    pdf_options = converter.format_to_options[InputFormat.PDF]
    assert pdf_options.pipeline_options.generate_picture_images is False
    assert pdf_options.backend_options.include_bitmap_images is False

def test_preflight_rejects_oversized_page_count_before_processing(monkeypatch,tmp_path):
    import sys
    from types import SimpleNamespace
    import parse_pdf
    class Pdf:
        def __init__(self,path): pass
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def __len__(self): return parse_pdf.MAX_PDF_PAGES+1
    monkeypatch.setitem(sys.modules,'pypdfium2',SimpleNamespace(PdfDocument=Pdf))
    with pytest.raises(ValueError,match='1000 trang'):
        preflight(tmp_path/'large.pdf')

def test_preflight_rejects_huge_render_dimensions(monkeypatch,tmp_path):
    import sys
    from types import SimpleNamespace
    import parse_pdf
    class Page:
        def get_size(self): return (100,100)
    class Pdf:
        def __init__(self,path): pass
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def __len__(self): return 1
        def __getitem__(self,index): return Page()
    monkeypatch.setattr(parse_pdf,'MAX_RENDERED_PIXELS',100)
    monkeypatch.setitem(sys.modules,'pypdfium2',SimpleNamespace(PdfDocument=Pdf))
    with pytest.raises(ValueError,match='vượt giới hạn kích thước render'):
        preflight(tmp_path/'huge-page.pdf')

@pytest.mark.parametrize('payload',[b'',b'not a PDF'])
def test_preflight_reports_empty_or_corrupt_pdf_actionably(tmp_path,payload):
    path=tmp_path/'invalid.pdf';path.write_bytes(payload)
    with pytest.raises(ValueError,match='PDF rỗng, hỏng, có mật khẩu'):
        preflight(path)

def test_preflight_rejects_password_protected_pdf_actionably(tmp_path):
    from reportlab.lib.pdfencrypt import StandardEncryption
    from reportlab.pdfgen import canvas
    path=tmp_path/'encrypted.pdf'
    writer=canvas.Canvas(str(path),encrypt=StandardEncryption('fixture-password'))
    writer.drawString(40,40,'Synthetic encrypted fixture.');writer.showPage();writer.save()
    with pytest.raises(ValueError,match='PDF rỗng, hỏng, có mật khẩu'):
        preflight(path)

def test_checkpoint_cannot_reuse_changed_settings_or_corrupt_body(tmp_path):
    import hashlib
    from parse_pdf import atomic_json, checkpoint_read
    body = {'key':'original','page_range':[1,8],'blocks':[],'issues':[]}
    record = {'body':body,'sha256':hashlib.sha256(json_text(body).encode()).hexdigest()}
    path=tmp_path/'part.json';atomic_json(path,record)
    assert checkpoint_read(path,'original',[1,8]) == body
    assert checkpoint_read(path,'changed',[1,8]) is None
    assert checkpoint_read(path,'original',[9,16]) is None
    record['body']['blocks']=[{'text':'tampered'}];atomic_json(path,record)
    assert checkpoint_read(path,'original',[1,8]) is None

def test_docling_export_streams_verified_checkpoints_in_page_order(tmp_path):
    import hashlib
    from parse_pdf import write_docling_export
    parts=tmp_path/'parts';parts.mkdir()
    pages=[{'page':i,'route':'native'} for i in range(1,10)]
    for start,end in ((1,8),(9,9)):
        body={'key':'extract','page_range':[start,end],
              'document':{'page_range':[start,end],'labels':['fixture']},
              'blocks':[],'issues':[],'confidence':{}}
        checksum=hashlib.sha256(json_text(body).encode()).hexdigest()
        (parts/f'{start:04d}-{end:04d}.json').write_text(
            json_text({'body':body,'sha256':checksum}),encoding='utf-8')
    write_docling_export(parts,tmp_path,'extract',pages)
    result=json.loads((tmp_path/'docling.json').read_text(encoding='utf-8'))
    assert result==[{'page_range':[1,8],'labels':['fixture']},
                    {'page_range':[9,9],'labels':['fixture']}]
    assert not (tmp_path/'docling.json.tmp').exists()

def test_docling_export_rejects_missing_or_tampered_checkpoint(tmp_path):
    import hashlib
    from parse_pdf import write_docling_export
    pages=[{'page':1,'route':'native'}]
    with pytest.raises(ValueError,match='Missing or invalid'):
        write_docling_export(tmp_path/'parts',tmp_path,'extract',pages)
    parts=tmp_path/'parts';parts.mkdir()
    body={'key':'extract','page_range':[1,1],'document':{'text':'fixture'}}
    (parts/'0001-0001.json').write_text(json_text({'body':body,'sha256':'0'*64}),encoding='utf-8')
    with pytest.raises(ValueError,match='Missing or invalid'):
        write_docling_export(parts,tmp_path,'extract',pages)

def test_accelerator_selection_is_explicit(monkeypatch):
    from parse_pdf import accelerator_device
    import torch
    import psutil
    from types import SimpleNamespace
    monkeypatch.delenv('DOCLING_DEVICE', raising=False)
    monkeypatch.setattr(torch.cuda, 'is_available', lambda: False)
    assert accelerator_device() == 'cpu'
    monkeypatch.setenv('DOCLING_DEVICE', 'auto')
    monkeypatch.setattr(torch.cuda, 'is_available', lambda: True)
    monkeypatch.setattr(torch.cuda, 'mem_get_info', lambda: (2*1024**3, 8*1024**3))
    monkeypatch.setattr(psutil, 'virtual_memory', lambda: SimpleNamespace(available=2*1024**3))
    assert accelerator_device() == 'cuda'
    monkeypatch.setattr(torch.cuda, 'mem_get_info', lambda: (1024**3, 8*1024**3))
    assert accelerator_device() == 'cpu'
    monkeypatch.setattr(torch.cuda, 'mem_get_info', lambda: (2*1024**3, 8*1024**3))
    monkeypatch.setattr(psutil, 'virtual_memory', lambda: SimpleNamespace(available=512*1024**2))
    assert accelerator_device() == 'cpu'
    monkeypatch.setattr(psutil, 'virtual_memory', lambda: SimpleNamespace(available=2*1024**3))
    monkeypatch.setattr(torch.cuda, 'is_available', lambda: False)
    assert accelerator_device() == 'cpu'
    monkeypatch.setenv('DOCLING_DEVICE', 'cuda')
    with pytest.raises(RuntimeError, match='unavailable'):
        accelerator_device()
    monkeypatch.setattr(torch.cuda, 'is_available', lambda: True)
    monkeypatch.setattr(torch.cuda, 'mem_get_info', lambda: (1024**3, 8*1024**3))
    with pytest.raises(RuntimeError, match='headroom'):
        accelerator_device()
    monkeypatch.setenv('DOCLING_DEVICE', 'invalid')
    with pytest.raises(ValueError, match='DOCLING_DEVICE'):
        accelerator_device()

def test_routes_and_override(tmp_path):
    pdf = fixtures(tmp_path)
    assert [p['route'] for p in preflight(pdf)] == ['native', 'full', 'hybrid']
    assert [p['route'] for p in preflight(pdf, 'off')] == ['native']*3
    assert [p['route'] for p in preflight(pdf, 'force')] == ['full']*3

def test_chunks_preserve_source_and_page():
    text = ('Không thay đổi số 0,5 mg. Tiếng Việt cần giữ dấu.\n' * 30)
    provenance = [{'page_no': 7, 'bbox': {'l': 1, 't': 2, 'r': 3, 'b': 4}}]
    block = {'id': 2, 'text': text, 'provenance': provenance, 'label': 'text', 'needs_review': True}
    chunks = split_blocks([block], len, target=128)
    assert len(chunks)>1
    covered = set()
    for c in chunks:
        assert c['text'] == text[c['start']:c['end']]
        assert c['tokens'] <= 128 and c['provenance'] == provenance
        assert c['verified'] is False
        covered.update(range(c['start'], c['end']))
    assert covered == set(range(len(text)))


def test_token_overlap_longer_than_character_overlap_keeps_exact_offsets():
    import math
    text=('| Repeated cell | 0.5 mg | Keep the original text |\n'*90)
    block={'id':191,'text':text,'label':'table','needs_review':True,'provenance':[{'page_no':11}]}
    count=lambda value:math.ceil(len(value)/4)+2
    chunks=split_blocks([block],count,target=128)
    assert len(chunks)>1
    covered=set()
    for chunk in chunks:
        assert chunk['text']==text[chunk['start']:chunk['end']]
        assert chunk['tokens']<=128 and chunk['provenance']==block['provenance']
        covered.update(range(chunk['start'],chunk['end']))
    assert covered==set(range(len(text)))

def test_terminal_overlap_is_resolved_exactly_and_missing_text_is_rejected(monkeypatch):
    import langchain_text_splitters
    source='Engineering first label; second label; final label.'
    class Splitter:
        def __init__(self,**kwargs):pass
        def split_text(self,text):return [text[:35],text[20:]]
    monkeypatch.setattr(langchain_text_splitters,'RecursiveCharacterTextSplitter',Splitter)
    block={'id':7,'text':source,'label':'text','needs_review':True,'provenance':[{'page_no':1}]}
    # Valid terminal source overlap may exceed the heuristic alignment bound.
    chunks=split_blocks([block],lambda s:(len(s)+2)//3+2,target=32)
    assert chunks[-1]['start']==20 and chunks[-1]['end']==len(source)
    assert all(source[c['start']:c['end']]==c['text'] for c in chunks)
    monkeypatch.setattr(Splitter,'split_text',lambda self,text:[text[:5],text[-5:]])
    with pytest.raises(ValueError,match='omitted source content'):
        split_blocks([block],len,target=32)

def test_corrupt_text_flagged():
    assert quality('Tiếng Việt 0,5 mg')['suspect_text'] is False
    assert quality('Không \ufffd')['suspect_text'] is True

def test_citation_metadata_requires_issuer_version_and_source():
    source = {'tieu_de': 'Tài liệu thử', 'don_vi_phat_hanh': 'Đơn vị thử',
              'url': 'https://example.org/document.pdf', 'ngay_truy_cap': '2026-10-07', 'nam': 2026}
    validate_source(source)
    with pytest.raises(ValueError): validate_source({**source, 'url': 'file:///local.pdf'})
    with pytest.raises(ValueError): validate_source({**source, 'don_vi_phat_hanh': ''})
    with pytest.raises(ValueError): validate_source({**source, 'nam': None})

def test_busy_worker_does_not_create_partial_draft(tmp_path, monkeypatch):
    from filelock import FileLock
    import parse_pdf
    # Exercise contention without waiting for a real document worker's lock.
    monkeypatch.setattr(parse_pdf, 'ROOT', tmp_path)
    (tmp_path/'cache').mkdir(exist_ok=True)
    output = tmp_path/'output'
    with FileLock(str(tmp_path/'cache/ingestion.lock')):
        with pytest.raises(RuntimeError, match='Another PDF/OCR job'):
            parse(tmp_path/'missing.pdf', output)
    assert not output.exists()

def test_missing_confidence_is_valid_json_null():
    assert json.loads(json_text({'ocr':float('nan'), 'rows':[float('inf'),0.95]})) == {'ocr':None,'rows':[None,0.95]}

def test_empty_table_warning_is_visible_in_preview(tmp_path):
    write_preview({'status':'needs_review','blocks':[], 'issues':[
        {'type':'empty_table','blocking':True, 'provenance':[{'page_no':2}]}]}, tmp_path)
    text = (tmp_path/'preview.md').read_text(encoding='utf-8')
    assert 'bảng trang 2' in text and 'chưa được đưa vào chunk' in text

def test_missing_diagram_text_is_blocking_review_only(tmp_path):
    from parse_pdf import missing_content_issue
    source='\n'.join(f'Engineering source line {i}: preserve this exact diagram label and its branch.' for i in range(8))
    issue=missing_content_issue(source,'64',[{'page_no':64}])
    assert issue['blocking'] and issue['type']=='low_text_coverage'
    assert issue['recovery_for_review']['text']==source
    assert issue['recovery_for_review']['included_in_chunks'] is False
    assert issue['recovery_for_review']['structure_verified'] is False
    write_preview({'status':'needs_review','blocks':[],'issues':[issue]},tmp_path)
    assert 'thiếu chữ trang 64' in (tmp_path/'preview.md').read_text(encoding='utf-8')

def test_coverage_accepts_reordered_text_and_flags_major_omission():
    from parse_pdf import missing_content_issue
    text='\n'.join(f'Engineering row {i} contains distinct label {i} and unchanged value.' for i in range(10))
    assert missing_content_issue(text,'\n'.join(reversed(text.splitlines())),[{'page_no':1}]) is None
    assert missing_content_issue(text,'Engineering row zero',[{'page_no':1}]) is not None
    assert missing_content_issue('Trang bìa','',[{'page_no':1}]) is None

def test_extract_picture_descendants_without_losing_review_context():
    from docling_core.types.doc import DoclingDocument, DocItemLabel
    from parse_pdf import document_items, inside_picture
    doc=DoclingDocument(name='Engineering diagram fixture')
    picture=doc.add_picture()
    label=doc.add_text(label=DocItemLabel.TEXT,text='Engineering left branch label',parent=picture)
    plain=doc.add_text(label=DocItemLabel.TEXT,text='Ordinary paragraph')
    assert label not in [item for item,_ in doc.iterate_items()]
    assert label in [item for item,_ in document_items(doc)]
    assert inside_picture(label,doc)
    assert not inside_picture(plain,doc)

def test_converter_pool_reuses_routes_evicts_and_cleans_on_failure():
    from parse_pdf import ConverterPool
    created=[]
    def factory(route):
        value=object();created.append((route,value));return value
    pool=ConverterPool('cpu',factory=factory,headroom=lambda:True)
    with pytest.raises(RuntimeError):
        with pool:
            native=pool.get('native');hybrid=pool.get('hybrid')
            assert pool.get('native') is native
            pool.get('full')
            assert list(pool.items)==['native','full']
            assert len(created)==3
            raise RuntimeError('Interrupted engineering job')
    assert not pool.items

def test_auto_converter_pool_falls_back_to_cpu_when_cuda_headroom_drops():
    from parse_pdf import ConverterPool
    devices=[]
    def factory(route, device=None):
        devices.append(device)
        return object()
    with ConverterPool('cuda', factory=factory, headroom=lambda:False,
                       allow_cpu_fallback=True,cpu_headroom=lambda:True) as pool:
        pool.get('hybrid')
        assert pool.device == 'cpu'
        assert pool.fallback_reason == 'headroom'
        assert devices == ['cpu']

def test_auto_cuda_oom_retries_the_same_batch_once_on_cpu(monkeypatch):
    from parse_pdf import ConverterPool, convert_batch
    import torch
    monkeypatch.setattr(torch.cuda, 'empty_cache', lambda: None)
    calls=[]
    changed=[]
    class Converter:
        def __init__(self, device): self.device=device
        def convert(self, path, page_range):
            calls.append((self.device, path, page_range))
            if self.device == 'cuda': raise RuntimeError('CUDA out of memory while allocating fixture tensor')
            return 'converted-on-cpu'
    def factory(route, device=None): return Converter(device)
    with ConverterPool('cuda', factory=factory, headroom=lambda:True,
                       allow_cpu_fallback=True,cpu_headroom=lambda:True) as pool:
        result=convert_batch(pool,'hybrid','fixture.pdf',(9,16),on_device_change=changed.append)
    assert result == 'converted-on-cpu'
    assert calls == [('cuda','fixture.pdf',(9,16)),('cpu','fixture.pdf',(9,16))]
    assert changed == ['cpu']
    assert pool.fallback_reason == 'cuda_oom'


def test_auto_cuda_pipeline_runtime_error_retries_same_batch_on_cpu(monkeypatch):
    from parse_pdf import ConverterPool, convert_batch
    import torch
    monkeypatch.setattr(torch.cuda,'empty_cache',lambda:None)
    calls=[];changed=[]
    class Converter:
        def __init__(self,device): self.device=device
        def convert(self,path,page_range):
            calls.append((self.device,path,page_range))
            if self.device=='cuda': raise RuntimeError('Attempted to access the data pointer on an invalid python storage.')
            return 'converted-on-cpu'
    def factory(route,device=None): return Converter(device)
    with ConverterPool('cuda',factory=factory,headroom=lambda:True,
                       allow_cpu_fallback=True,cpu_headroom=lambda:True) as pool:
        result=convert_batch(pool,'full','fixture.pdf',(1,2),on_device_change=changed.append)
    assert result=='converted-on-cpu'
    assert calls==[('cuda','fixture.pdf',(1,2)),('cpu','fixture.pdf',(1,2))]
    assert changed==['cpu'] and pool.fallback_reason=='cuda_pipeline_error'


def test_auto_cuda_error_does_not_fallback_without_cpu_headroom():
    from parse_pdf import ConverterPool, convert_batch
    calls=[]
    class Converter:
        def __init__(self,device): self.device=device
        def convert(self,path,page_range):
            calls.append(self.device)
            raise RuntimeError('CUDA allocator failed while building the pipeline')
    with ConverterPool('cuda',factory=lambda route,device=None:Converter(device),
                       headroom=lambda:True,allow_cpu_fallback=True,
                       cpu_headroom=lambda:False) as pool:
        with pytest.raises(RuntimeError,match='CUDA allocator failed'):
            convert_batch(pool,'hybrid','fixture.pdf',(2,3))
    assert calls==['cuda']

def test_cuda_oom_detection_is_specific():
    from parse_pdf import is_cuda_out_of_memory
    assert is_cuda_out_of_memory(RuntimeError('CUDA error: out of memory'))
    assert is_cuda_out_of_memory(RuntimeError('CUDNN_STATUS_ALLOC_FAILED'))
    assert not is_cuda_out_of_memory(RuntimeError('network request timed out'))

def test_converter_pool_does_not_keep_second_model_without_headroom():
    from parse_pdf import ConverterPool
    with ConverterPool('cpu',factory=lambda route:object(),headroom=lambda:False) as pool:
        pool.get('native');pool.get('hybrid')
        assert list(pool.items)==['hybrid']

def test_converter_pool_releases_other_route_when_headroom_falls():
    from parse_pdf import ConverterPool
    budget=[True]
    with ConverterPool('cpu',factory=lambda route:object(),headroom=lambda:budget[0]) as pool:
        native=pool.get('native');pool.get('hybrid')
        budget[0]=False
        assert pool.get('native') is native
        assert list(pool.items)==['native']

def _lossless_sof3_jpeg(width=64,height=64):
    import struct
    def segment(marker,payload):
        return b'\xff'+bytes([marker])+struct.pack('>H',len(payload)+2)+payload
    bits=bytearray(16);bits[4]=17  # seventeen five-bit codes, including category zero
    dht=b'\x00'+bytes(bits)+bytes(range(17))
    sof=struct.pack('>BHHB',8,height,width,1)+b'\x01\x11\x00'
    sos=b'\x01\x01\x00\x01\x00\x00'
    # Every predicted sample is 128, so each SOF3 difference uses category zero.
    sample_count=width*height
    bit_count=sample_count*5
    entropy=bytearray((bit_count+7)//8)
    remainder=bit_count%8
    if remainder:
        entropy[-1]=(1<<(8-remainder))-1
    return b'\xff\xd8'+segment(0xC4,dht)+segment(0xC3,sof)+segment(0xDA,sos)+bytes(entropy)+b'\xff\xd9'

def test_pillow_lossless_sof3_draft_is_disabled_but_lossy_jpeg_still_scales(tmp_path):
    from PIL import Image
    from io import BytesIO
    from parse_pdf import configure
    configure()

    lossless=Image.open(BytesIO(_lossless_sof3_jpeg()))
    assert lossless.format=='JPEG' and lossless.size==(64,64)
    assert lossless.draft('L',(8,8)) is None
    assert lossless.size==(64,64)
    lossless.thumbnail((8,8))
    assert lossless.size==(8,8)
    assert lossless.getpixel((0,0))==128

    baseline_path=tmp_path/'baseline.jpg'
    Image.new('RGB',(64,64),(24,80,120)).save(baseline_path,format='JPEG')
    baseline=Image.open(baseline_path)
    assert baseline.draft('RGB',(8,8)) is not None
    assert baseline.size==(8,8)
