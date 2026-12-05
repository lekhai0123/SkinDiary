"""The admin parser timeout must terminate only its own child process tree."""
import subprocess
import sys
import time

import psutil
import pytest

from admin_worker import (MIN_PARSER_AVAILABLE_RAM_BYTES, ParserExecutionTimeout,
    ParserMemoryLimit, parser_timeout_seconds, run_parser_command, worker_loop)


def test_parser_timeout_kills_owned_child_and_descendant(tmp_path):
    pid_file=tmp_path/'descendant.pid'
    child_code='import time; time.sleep(60)'
    parent_code=(
        'import subprocess,sys,time; '
        f'p=subprocess.Popen([sys.executable,"-c",{child_code!r}]); '
        f'open({str(pid_file)!r},"w").write(str(p.pid)); '
        'time.sleep(60)'
    )
    started=time.monotonic()
    with pytest.raises(ParserExecutionTimeout):
        run_parser_command([sys.executable,'-c',parent_code],timeout_seconds=0.5)
    assert time.monotonic()-started < 8
    descendant_pid=int(pid_file.read_text())
    deadline=time.monotonic()+3
    while time.monotonic()<deadline and psutil.pid_exists(descendant_pid):
        try:
            if psutil.Process(descendant_pid).status()==psutil.STATUS_ZOMBIE:
                break
        except psutil.NoSuchProcess:
            break
        time.sleep(0.05)
    with pytest.raises(psutil.NoSuchProcess):
        psutil.Process(descendant_pid).status()


def test_parser_memory_floor_kills_only_owned_process_tree(tmp_path,monkeypatch):
    pid_file=tmp_path/'memory-descendant.pid'
    child_code='import time; time.sleep(60)'
    parent_code=(
        'import subprocess,sys,time; '
        f'p=subprocess.Popen([sys.executable,"-c",{child_code!r}]); '
        f'open({str(pid_file)!r},"w").write(str(p.pid)); '
        'time.sleep(60)'
    )
    samples=iter([MIN_PARSER_AVAILABLE_RAM_BYTES*2,MIN_PARSER_AVAILABLE_RAM_BYTES*2,1])
    monkeypatch.setattr('admin_worker.available_system_memory_bytes',lambda:next(samples))
    with pytest.raises(ParserMemoryLimit):
        run_parser_command([sys.executable,'-c',parent_code],timeout_seconds=10)
    descendant_pid=int(pid_file.read_text())
    deadline=time.monotonic()+3
    while time.monotonic()<deadline and psutil.pid_exists(descendant_pid):
        try:
            if psutil.Process(descendant_pid).status()==psutil.STATUS_ZOMBIE:
                break
        except psutil.NoSuchProcess:
            break
        time.sleep(0.05)
    with pytest.raises(psutil.NoSuchProcess):
        psutil.Process(descendant_pid).status()


def test_parser_refuses_to_start_below_memory_floor(monkeypatch):
    monkeypatch.setattr('admin_worker.available_system_memory_bytes',lambda:1)
    with pytest.raises(ParserMemoryLimit):
        run_parser_command([sys.executable,'-c','raise SystemExit(0)'],timeout_seconds=5)


def test_parser_timeout_configuration_is_bounded(monkeypatch):
    monkeypatch.delenv('ADMIN_PARSER_TIMEOUT_SECONDS',raising=False)
    assert parser_timeout_seconds()==6*60*60
    monkeypatch.setenv('ADMIN_PARSER_TIMEOUT_SECONDS','120')
    assert parser_timeout_seconds()==120
    for value in ('bad','59','43201'):
        monkeypatch.setenv('ADMIN_PARSER_TIMEOUT_SECONDS',value)
        with pytest.raises(ValueError):
            parser_timeout_seconds()


def test_parser_command_rejects_nonzero_exit_without_copying_output(monkeypatch):
    with pytest.raises(RuntimeError,match='status 7'):
        run_parser_command([sys.executable,'-c','raise SystemExit(7)'],timeout_seconds=5)


def test_worker_cooperative_stop_skips_claiming_or_recovering_jobs(tmp_path):
    class Store:
        def connect(self):
            raise AssertionError('A pending stop must be observed before DB recovery.')
    claimed=[]
    worker_loop(Store(),tmp_path,once=True,process=lambda *_:claimed.append(True),stop_requested=lambda:True)
    assert claimed==[]


def test_worker_cooperative_stop_waits_until_current_job_finishes(tmp_path):
    class Connection:
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def execute(self,*args): pass
    class Store:
        def connect(self): return Connection()
    completed=[]
    def process(*_): completed.append(True); return True
    worker_loop(Store(),tmp_path,process=process,stop_requested=lambda:bool(completed))
    assert completed==[True]

