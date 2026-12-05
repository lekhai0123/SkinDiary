"""Authenticated dashboard telemetry; no process listings or machine identifiers."""
import csv
from datetime import datetime, timezone
import math
import subprocess
import threading
import time
import psutil


def number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) and result >= 0 else None
    except (ValueError, TypeError):
        return None


def gpu_metrics(run=subprocess.run):
    try:
        result = run(['nvidia-smi', '--query-gpu=name,utilization.gpu,memory.used,memory.total',
                      '--format=csv,noheader,nounits'], capture_output=True, text=True,
                     timeout=2, check=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        devices = []
        for row in csv.reader(result.stdout.splitlines()):
            if len(row) != 4:
                continue
            name, utilization, used, total = [field.strip() for field in row]
            used = number(used); total = number(total); utilization = number(utilization)
            devices.append({'name': name[:160], 'utilization_percent': utilization if utilization is not None and utilization <= 100 else None,
                            'memory_used_bytes': int(used*1024**2) if used is not None else None,
                            'memory_total_bytes': int(total*1024**2) if total is not None and total > 0 else None})
        return {'status': 'ok' if devices else 'unavailable', 'devices': devices}
    except (OSError, subprocess.SubprocessError):
        return {'status': 'unavailable', 'devices': []}


class ResourceMonitor:
    def __init__(self, system=psutil, run=subprocess.run, clock=time.monotonic):
        self.system = system; self.run = run; self.clock = clock
        self.lock = threading.Lock(); self.cached = None; self.last = None

    def sample(self):
        with self.lock:
            now = self.clock()
            if self.cached is not None and now-self.last < 5:
                return self.cached
            cpu = self.system.cpu_percent(interval=None)
            # The first nonblocking psutil sample has no measurement interval.
            cpu = number(cpu) if self.last is not None else None
            if cpu is not None and cpu > 100:
                cpu = None
            memory = self.system.virtual_memory()
            self.cached = {'sampled_at': datetime.now(timezone.utc).isoformat(),
                           'cpu': {'utilization_percent': cpu},
                           'ram': {'total_bytes': memory.total, 'used_bytes': memory.total-memory.available,
                                   'utilization_percent': round(100*(memory.total-memory.available)/memory.total, 1)},
                           'gpu': gpu_metrics(self.run)}
            self.last = now
            return self.cached
