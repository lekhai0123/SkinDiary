"""Extraction-only ETA from this run; no fixed benchmark rates or document text."""
from collections import Counter, defaultdict
import math
import statistics
import time

ROUTES = ('native', 'hybrid', 'full')

class ParseProgress:
    def __init__(self, pages, sha256, device, started=None, max_batch_pages=8):
        self.pages = pages
        self.sha256 = sha256
        self.device = device
        self.started = time.perf_counter() if started is None else started
        self.samples = defaultdict(list)
        self.seen = Counter()
        self.max_batch_pages = max_batch_pages

    def observe(self, route, count, seconds, cached=False):
        if cached:
            return
        if route not in ROUTES or count <= 0 or not math.isfinite(seconds) or seconds <= 0:
            raise ValueError('Invalid extraction timing sample')
        self.seen[route] += 1
        # Initial conversion may include lazy model initialization. It is elapsed
        # work, not representative steady-state per-page throughput.
        if self.seen[route] > 1:
            self.samples[route].append((count,seconds/count))
            self.samples[route] = self.samples[route][-16:]

    @staticmethod
    def _size_group(count):
        return 0 if count<=2 else 1 if count<=4 else 2

    def _remaining_batches(self, completed):
        index=completed
        while index<len(self.pages):
            route=self.pages[index]['route'];end=index+1
            while end<len(self.pages) and end-index<self.max_batch_pages and self.pages[end]['route']==route:
                end+=1
            yield route,end-index
            index=end

    def snapshot(self, completed, phase='extracting', current_range=None, **extra):
        if not 0 <= completed <= len(self.pages):
            raise ValueError('Invalid completed page count')
        remaining = Counter(p['route'] for p in self.pages[completed:])
        eta = {'scope':'extraction', 'status':'calibrating',
               'observed_batches':sum(len(v) for v in self.samples.values())}
        if not remaining:
            eta.update(status='complete', lower_seconds=0, upper_seconds=0)
        elif all(route in ROUTES and len(self.samples[route]) >= 2 for route in remaining):
            low = high = expected = 0.0
            for route,count in self._remaining_batches(completed):
                matched=[rate for size,rate in self.samples[route] if self._size_group(size)==self._size_group(count)]
                values=matched if len(matched)>=2 else [rate for _,rate in self.samples[route]]
                # Observed spread + 30% margin: a heuristic interval, not a
                # statistically calibrated confidence interval.
                low += count*min(values)*.7
                high += count*max(values)*1.3
                expected += count*statistics.median(values)
            eta.update(status='estimated', lower_seconds=max(1,math.floor(low)),
                       upper_seconds=max(1,math.ceil(high)),expected_seconds=max(1,round(expected)))
        body = {'schema_version':2,'sha256':self.sha256,'device':self.device,
                'completed_pages':completed,'total_pages':len(self.pages),'phase':phase,
                'elapsed_seconds':round(max(0,time.perf_counter()-self.started),3),
                'updated_at':time.time(),'eta':eta}
        if current_range is not None:
            body['current_range'] = current_range
        body.update(extra)
        return body

def public_progress(progress, expected_sha):
    """Validate telemetry at the API boundary; keep old progress files usable."""
    if not isinstance(progress,dict) or progress.get('sha256') != expected_sha:
        return None
    completed,total = progress.get('completed_pages'),progress.get('total_pages')
    if (type(completed) is not int or type(total) is not int or not 0 <= completed <= total or total <= 0
        or progress.get('device') not in ('cpu','cuda')
        or progress.get('phase') not in ('extracting','chunking','complete')):
        return None
    result={key:progress[key] for key in ('completed_pages','total_pages','device','phase')}
    def finite(value):
        return type(value) in (int,float) and math.isfinite(value) and 0 <= value <= 10**10
    for key in ('elapsed_seconds','last_batch_seconds','updated_at'):
        if finite(progress.get(key)):
            result[key]=progress[key]
    eta=progress.get('eta')
    if (isinstance(eta,dict) and eta.get('scope')=='extraction'
        and eta.get('status') in ('calibrating','estimated','complete')):
        status=eta['status'];low=eta.get('lower_seconds');high=eta.get('upper_seconds')
        if status=='calibrating' or (finite(low) and finite(high) and low <= high
                                     and (status!='complete' or (low==high==0 and completed==total))):
            result['eta']={'scope':'extraction','status':status}
            if status!='calibrating':result['eta'].update(lower_seconds=low,upper_seconds=high)
            expected=eta.get('expected_seconds')
            if status=='estimated' and finite(expected) and low<=expected<=high:
                result['eta']['expected_seconds']=expected
    return result
