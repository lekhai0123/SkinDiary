"""One local durable PostgreSQL job worker; OCR runs outside the web API."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import psycopg
from dotenv import load_dotenv
from psycopg.types.json import Jsonb
from admin_store import AdminStore,ROOT
from kb_pipeline import digest
from ocr.parse_pdf import parse, ParserBusyError

load_dotenv(ROOT/'.env')

DEFAULT_PARSER_TIMEOUT_SECONDS = 6 * 60 * 60
MIN_PARSER_TIMEOUT_SECONDS = 60
MAX_PARSER_TIMEOUT_SECONDS = 12 * 60 * 60
MIN_PARSER_AVAILABLE_RAM_BYTES = 768 * 1024**2


class ParserExecutionTimeout(TimeoutError):
    """The isolated parser exceeded its configured wall-clock limit."""


class ParserMemoryLimit(RuntimeError):
    """Available system memory crossed the emergency floor during parsing."""


def parser_timeout_seconds():
    raw=os.environ.get('ADMIN_PARSER_TIMEOUT_SECONDS',str(DEFAULT_PARSER_TIMEOUT_SECONDS))
    try:value=int(raw)
    except (TypeError,ValueError) as exc:raise ValueError('ADMIN_PARSER_TIMEOUT_SECONDS must be an integer.') from exc
    if not MIN_PARSER_TIMEOUT_SECONDS <= value <= MAX_PARSER_TIMEOUT_SECONDS:
        raise ValueError('ADMIN_PARSER_TIMEOUT_SECONDS must be between 60 and 43200.')
    return value


def _terminate_process_tree(process):
    """Stop only the parser child and descendants started for this job."""
    import psutil
    try:root=psutil.Process(process.pid)
    except psutil.NoSuchProcess:
        process.wait()
        return
    try:children=root.children(recursive=True)
    except psutil.NoSuchProcess:children=[]
    try:root.terminate()
    except psutil.NoSuchProcess:pass
    for child in children:
        try:child.terminate()
        except psutil.NoSuchProcess:pass
    tracked=[root,*children]
    _,alive=psutil.wait_procs(tracked,timeout=3)
    for item in alive:
        try:item.kill()
        except psutil.NoSuchProcess:pass
    psutil.wait_procs(alive,timeout=3)
    try:process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        process.kill();process.wait()


def available_system_memory_bytes():
    import psutil
    return psutil.virtual_memory().available


def run_parser_command(command,timeout_seconds=None):
    """Run parser silently; resource guards kill only this owned process tree."""
    timeout_seconds=parser_timeout_seconds() if timeout_seconds is None else timeout_seconds
    if available_system_memory_bytes() < MIN_PARSER_AVAILABLE_RAM_BYTES:
        raise ParserMemoryLimit('System memory is already below the parser emergency floor.')
    process=subprocess.Popen(command,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                             cwd=str(ROOT),close_fds=True)
    deadline=time.monotonic()+timeout_seconds
    while True:
        remaining=deadline-time.monotonic()
        if remaining <= 0:
            _terminate_process_tree(process)
            raise ParserExecutionTimeout(f'PDF parser exceeded {timeout_seconds} seconds.')
        try:
            code=process.wait(timeout=min(1.0,remaining))
            break
        except subprocess.TimeoutExpired:
            if available_system_memory_bytes() < MIN_PARSER_AVAILABLE_RAM_BYTES:
                _terminate_process_tree(process)
                raise ParserMemoryLimit('System memory crossed the parser emergency floor.')
    if code:
        raise RuntimeError(f'Isolated PDF parser exited with status {code}.')


def run_parser_isolated(pdf,output,mode,source):
    """Run the production parser in the configured worker's Python environment."""
    output=Path(output)
    output.mkdir(parents=True,exist_ok=True)
    metadata_path=None
    try:
        with tempfile.NamedTemporaryFile('w',encoding='utf-8',suffix='.json',prefix='.source-',
                                         dir=output.parent,delete=False) as metadata:
            json.dump(source,metadata,ensure_ascii=False)
            metadata_path=Path(metadata.name)
        command=[sys.executable,str(ROOT/'ocr/parse_pdf.py'),str(pdf),'--output',str(output),
                 '--mode',mode,'--metadata',str(metadata_path)]
        run_parser_command(command)
    finally:
        if metadata_path is not None:
            metadata_path.unlink(missing_ok=True)


def process_one(store,runtime,parser=parse):
    with store.connect() as db:
        job = db.execute("SELECT * FROM tac_vu_nhap_tai_lieu WHERE trang_thai='cho_xu_ly' ORDER BY ngay_tao FOR UPDATE SKIP LOCKED LIMIT 1").fetchone()
        if not job: return False
        db.execute("UPDATE tac_vu_nhap_tai_lieu SET trang_thai='dang_xu_ly',bat_dau=now(),ket_thuc=NULL WHERE ma_tac_vu=%s",(job['ma_tac_vu'],))
    folder = Path(runtime)/str(job['ma_tac_vu'])
    try:
        pdf = folder/'source.pdf'
        if hashlib.sha256(pdf.read_bytes()).hexdigest()!=job['ma_bam_pdf']: raise ValueError('Hash PDF đã thay đổi.')
        if parser is parse:
            # The database only allows auto/off/force; a marker file selects fast mode.
            mode='fast' if (folder/'fast').exists() else job['che_do_ocr']
            run_parser_isolated(pdf,folder/'parsed',mode,job['thong_tin_nguon'])
        else:
            # Dependency injection keeps database tests deterministic and fast.
            parser(pdf,folder/'parsed',job['che_do_ocr'],job['thong_tin_nguon'])
        report = json.loads((folder/'parsed/document.json').read_text(encoding='utf-8'))
        if report['sha256']!=job['ma_bam_pdf'] or report['source']!=job['thong_tin_nguon']:
            raise ValueError('Kết quả parser không khớp tài liệu/metadata nguồn.')
        status = 'can_kiem_tra' if report['status']=='needs_review' else 'cho_duyet'
        with store.connect() as db:
            db.execute("UPDATE tac_vu_nhap_tai_lieu SET trang_thai=%s,ket_qua=%s,ma_bam_ket_qua=%s,ket_thuc=now() WHERE ma_tac_vu=%s AND trang_thai='dang_xu_ly'",
                       (status,Jsonb(report),digest(report),job['ma_tac_vu']))
    except ParserBusyError:
        with store.connect() as db:
            db.execute("UPDATE tac_vu_nhap_tai_lieu SET trang_thai='cho_xu_ly',bat_dau=NULL,thong_bao_loi=NULL WHERE ma_tac_vu=%s AND trang_thai='dang_xu_ly'",(job['ma_tac_vu'],))
        return False
    except ParserExecutionTimeout:
        message = 'Đã dừng vì vượt giới hạn thời gian xử lý PDF. Tiến độ/checkpoint đã lưu; hãy thử lại hoặc giảm số trang.'
        with store.connect() as db:
            db.execute("UPDATE tac_vu_nhap_tai_lieu SET trang_thai='loi',thong_bao_loi=%s,ket_thuc=now() WHERE ma_tac_vu=%s AND trang_thai='dang_xu_ly'",(message,job['ma_tac_vu']))
    except ParserMemoryLimit:
        message = 'Đã dừng để bảo vệ máy vì RAM khả dụng xuống dưới 768 MiB. Chờ hệ thống còn đủ RAM rồi thử lại; checkpoint hợp lệ được giữ lại.'
        with store.connect() as db:
            db.execute("UPDATE tac_vu_nhap_tai_lieu SET trang_thai='loi',thong_bao_loi=%s,ket_thuc=now() WHERE ma_tac_vu=%s AND trang_thai='dang_xu_ly'",(message,job['ma_tac_vu']))
    except Exception as exc:
        # No document text, secrets, or traceback is put in service logs.
        message = 'Không đọc được tài liệu. Kiểm tra PDF và môi trường OCR, rồi thử lại. ('+type(exc).__name__+')'
        with store.connect() as db:
            db.execute("UPDATE tac_vu_nhap_tai_lieu SET trang_thai='loi',thong_bao_loi=%s,ket_thuc=now() WHERE ma_tac_vu=%s AND trang_thai='dang_xu_ly'",(message,job['ma_tac_vu']))
    return True

def worker_loop(store,runtime,once=False,wait=time.sleep,process=process_one,stop_requested=lambda:False):
    needs_recovery=True
    while True:
        # The launcher requests a cooperative stop between jobs; an in-flight
        # document is allowed to finish so the DB and parser checkpoint stay valid.
        if stop_requested():
            return
        try:
            if needs_recovery:
                with store.connect() as db:
                    db.execute("UPDATE tac_vu_nhap_tai_lieu SET trang_thai='cho_xu_ly' WHERE trang_thai='dang_xu_ly'")
                    db.execute("UPDATE tac_vu_phuc_hoi_trang SET trang_thai='cho_xu_ly' WHERE trang_thai='dang_xu_ly'")
                needs_recovery=False
            did_work = process(store,runtime)
            if not did_work:
                from page_worker import process_page
                did_work=process_page(store,runtime)
        except psycopg.Error:
            if once: raise SystemExit('Database temporarily unavailable; queued job will be retried.')
            needs_recovery=True
            wait(5)
            continue
        if once: return
        if not did_work: wait(2)

if __name__=='__main__':
    args = argparse.ArgumentParser(); args.add_argument('--once',action='store_true'); flags=args.parse_args()
    store = AdminStore(os.environ['DATABASE_URL']); runtime = ROOT/'infra/runtime/admin-documents'
    # Prevent duplicate workers on one machine, including hidden launcher restarts.
    from filelock import FileLock
    (ROOT/'ocr/cache').mkdir(exist_ok=True)
    with FileLock(str(ROOT/'ocr/cache/admin-worker.lock'),timeout=0):
        stop_file=ROOT/'infra/runtime/admin-worker.stop'
        worker_loop(store,runtime,once=flags.once,stop_requested=stop_file.exists)
