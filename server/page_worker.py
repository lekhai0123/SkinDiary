"""Single-page recovery in the existing datn worker, never in the web process."""
import hashlib
import json
from copy import deepcopy
from pathlib import Path
from psycopg.types.json import Jsonb
from kb_pipeline import digest,MODEL,REVISION
from ocr.parse_pdf import ParserBusyError
from admin_worker import ParserExecutionTimeout,ParserMemoryLimit

def manual_report(text,page,target=384):
    from transformers import AutoTokenizer
    from ocr.parse_pdf import split_blocks
    cache=Path(__file__).parent/'embedding/cache/hub'
    tokenizer=AutoTokenizer.from_pretrained(MODEL,revision=REVISION,local_files_only=True,cache_dir=str(cache))
    block={'id':0,'text':text,'label':'text','route':'manual','needs_review':True,'provenance':[{'page_no':page}]}
    chunks=split_blocks([block],lambda s:len(tokenizer.encode(s)),target)
    if not chunks or any(len(c['text'])>4000 or not 1<=c['tokens']<=1024 for c in chunks):
        raise ValueError('Manual page exceeds chunk limits')
    return {'blocks':[block],'chunks':chunks,
            'issues':[],'empty_pages_requiring_review':[],'method':'manual','tokenizer_revision':REVISION}

def process_page(store,runtime,parser=None,manual=manual_report):
    with store.connect() as db:
        task=db.execute("SELECT * FROM tac_vu_phuc_hoi_trang WHERE trang_thai='cho_xu_ly' ORDER BY ngay_tao FOR UPDATE SKIP LOCKED LIMIT 1").fetchone()
        if not task:return False
        db.execute("UPDATE tac_vu_phuc_hoi_trang SET trang_thai='dang_xu_ly',thong_bao_loi=NULL WHERE ma_tac_vu_trang=%s",(task['ma_tac_vu_trang'],))
    try:
        job=store.job(task['ma_tac_vu']);page=task['so_trang']
        if job['trang_thai'] not in ('cho_duyet','can_kiem_tra') or job['ma_bam_ket_qua']!=task['ma_bam_ket_qua'] or digest(job['ket_qua'])!=task['ma_bam_ket_qua']:
            raise ValueError('Job changed')
        folder=Path(runtime)/str(task['ma_tac_vu']);source=folder/'source.pdf'
        if hashlib.sha256(source.read_bytes()).hexdigest()!=job['ma_bam_pdf']:raise ValueError('Source changed')
        if task['loai']=='nhap_tay':
            result=manual(task['van_ban'],page,job['ket_qua']['settings'].get('target',384))
        else:
            import pypdfium2 as pdfium
            work=folder/'page-recovery'/str(task['ma_tac_vu_trang']);work.mkdir(parents=True,exist_ok=True)
            single=work/'page.pdf'
            with pdfium.PdfDocument(str(source)) as original,pdfium.PdfDocument.new() as subset:
                subset.import_pages(original,pages=[page-1]);subset.save(str(single))
            if parser is None:
                # Keep page repair under the same wall-clock/process-tree guard
                # as full-document parsing. Injected parsers remain test-only.
                from admin_worker import run_parser_isolated
                run_parser_isolated(single,work/'parsed',task['che_do'],job['thong_tin_nguon'])
            else:
                parser(single,work/'parsed',task['che_do'],job['thong_tin_nguon'])
            parsed=json.loads((work/'parsed/document.json').read_text(encoding='utf-8'))
            if parsed['sha256']!=hashlib.sha256(single.read_bytes()).hexdigest() or parsed['source']!=job['thong_tin_nguon']:raise ValueError('Recovery provenance mismatch')
            result={key:deepcopy(parsed[key]) for key in ('blocks','chunks','issues','empty_pages_requiring_review')}
            for key in ('blocks','chunks','issues'):
                for item in result[key]:
                    for location in item.get('provenance',[]):
                        if location['page_no']!=1:raise ValueError('Unexpected recovered page')
                        location['page_no']=page
            result['empty_pages_requiring_review']=[page for _ in result['empty_pages_requiring_review']]
            result['method']='page_reparse';result['single_pdf_sha256']=parsed['sha256']
            result['settings']=parsed['settings']
        with store.connect() as db:
            current=db.execute('SELECT * FROM tac_vu_nhap_tai_lieu WHERE ma_tac_vu=%s FOR UPDATE',(task['ma_tac_vu'],)).fetchone()
            if current['ma_bam_ket_qua']!=task['ma_bam_ket_qua'] or current['trang_thai'] not in ('cho_duyet','can_kiem_tra'):raise ValueError('Job changed during recovery')
            db.execute("UPDATE tac_vu_phuc_hoi_trang SET trang_thai='san_sang',ket_qua=%s WHERE ma_tac_vu_trang=%s",(Jsonb(result),task['ma_tac_vu_trang']))
    except ParserExecutionTimeout:
        with store.connect() as db:
            db.execute("UPDATE tac_vu_phuc_hoi_trang SET trang_thai='loi',thong_bao_loi=%s WHERE ma_tac_vu_trang=%s",
                       ('Phục hồi trang vượt giới hạn thời gian. Checkpoint hợp lệ được giữ lại; hãy thử lại hoặc loại trang kèm lý do.',task['ma_tac_vu_trang']))
    except ParserMemoryLimit:
        with store.connect() as db:
            db.execute("UPDATE tac_vu_phuc_hoi_trang SET trang_thai='loi',thong_bao_loi=%s WHERE ma_tac_vu_trang=%s",
                       ('Đã dừng để bảo vệ máy vì RAM khả dụng xuống dưới 768 MiB. Hãy chờ đủ RAM rồi thử lại; bản đang dùng được giữ nguyên.',task['ma_tac_vu_trang']))
    except ParserBusyError:
        with store.connect() as db:
            db.execute("UPDATE tac_vu_phuc_hoi_trang SET trang_thai='cho_xu_ly',thong_bao_loi=NULL WHERE ma_tac_vu_trang=%s AND trang_thai='dang_xu_ly'",(task['ma_tac_vu_trang'],))
        return False
    except Exception as exc:
        with store.connect() as db:
            db.execute("UPDATE tac_vu_phuc_hoi_trang SET trang_thai='loi',thong_bao_loi=%s WHERE ma_tac_vu_trang=%s",('Không phục hồi được trang. Bản đang dùng vẫn được giữ. ('+type(exc).__name__+')',task['ma_tac_vu_trang']))
    return True
