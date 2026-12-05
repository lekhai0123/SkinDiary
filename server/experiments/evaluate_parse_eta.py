"""Replay ETA using only completed-batch observations; report single-book accuracy."""
import json,statistics,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from ocr.parse_pdf import preflight
from ocr.progress import ParseProgress
folder=ROOT/'experiments/full-parse-2026-10-16'
events=[json.loads(line) for line in (folder/'progress-events.jsonl').read_text(encoding='utf-8').splitlines()]
cutoff=next((i for i,e in enumerate(events) if e['phase']=='chunking'),None)
if cutoff is not None:events=events[:cutoff+1]
end=events[-1]['elapsed_seconds'] if cutoff is not None else None
pages=preflight(ROOT/'infra/runtime/admin-documents/62b05c77-21ae-4ff1-8f12-3886d83a2a9a/source.pdf')
progress=ParseProgress(pages,'benchmark','cuda')
predictions=[]
for e in events:
    if 'last_batch_seconds' not in e:continue
    start,finish=e['current_range']
    progress.observe(e['route'],finish-start+1,e['last_batch_seconds'])
    eta=progress.snapshot(e['completed_pages'])['eta']
    entry={'completed_pages':e['completed_pages'],'elapsed_seconds':e['elapsed_seconds'],
           'initial_eta':e['eta'],'batch_aware_eta':eta}
    if end is not None:entry['actual_remaining_seconds']=max(0,end-e['elapsed_seconds'])
    predictions.append(entry)

def summary(key):
    errors=[];coverage=[];widths=[]
    for p in predictions:
        eta=p[key];actual=p.get('actual_remaining_seconds')
        if eta['status']!='estimated' or actual is None or actual<30:continue
        lo,hi=eta['lower_seconds'],eta['upper_seconds']
        center=eta.get('expected_seconds',(lo+hi)/2)
        errors.append(abs(center-actual)/actual)
        coverage.append(lo<=actual<=hi);widths.append((hi-lo)/actual)
    return {'forecasts_evaluated':len(errors),'median_absolute_relative_error_percent':100*statistics.median(errors) if errors else None,
            'fraction_actual_within_heuristic_interval':sum(coverage)/len(coverage) if coverage else None,
            'median_interval_width_divided_by_actual_remaining':statistics.median(widths) if widths else None}
result={'complete':end is not None,'scope':'extraction only, forecasts with actual remaining >=30 seconds',
        'limitation':'one book; estimator adjusted while observing this run, not independent validation',
        'initial_estimator':summary('initial_eta'),'batch_aware_estimator':summary('batch_aware_eta'),
        'predictions':predictions}
(folder/'eta-evaluation.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in result.items() if k!='predictions'}))
