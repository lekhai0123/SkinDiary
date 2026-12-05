"""Replay the user's analyze_b.py using stdlib; never modify research data."""
from pathlib import Path
import csv
import hashlib
import json
import math

source=Path(__file__).resolve().parents[1]/'test/outputs/per_image.csv'
rows=list(csv.DictReader(source.open(encoding='utf-8-sig')))
id_rows=[r for r in rows if r['tier']=='test_clean']
pad=[r for r in rows if r['tier']=='pad_ufes']
non_skin=[r for r in rows if r['label']=='_nonskin']

def percentile(values,q):
    ordered=sorted(values);position=(len(ordered)-1)*q
    low=math.floor(position);high=math.ceil(position)
    return ordered[low]+(ordered[high]-ordered[low])*(position-low)

result={'status':'experimental_not_validated','source':str(source),'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
        'research_checkpoint_sha256':hashlib.sha256((source.parents[1]/'models/student_b0.pth').read_bytes()).hexdigest(),
        'selection_split':'test_clean','selection_leaks_test':True,'quality_tier_c_available':False,
        'energy_definition':'positive_T_logsumexp_logits_over_T','temperature':1.0,'candidates':[],
        'limitations':['Thresholds selected on test_clean are not independent test results.','No quality threshold/calibrated model configuration supplied.']}
for score in ['conf','energy']:
    for tpr in [.95,.90,.80]:
        threshold=percentile([float(r[score]) for r in id_rows],1-tpr)
        rate=lambda subset:sum(float(r[score])<threshold for r in subset)/len(subset) if subset else None
        result['candidates'].append({'score':score,'target_id_retention':tpr,'threshold':threshold,'id_retained':1-rate(id_rows),'pad_rejected':rate(pad),'non_skin_rejected':rate(non_skin)})
out=Path(__file__).resolve().parent/'data/threshold_candidates.json'
out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'status':result['status'],'candidate_count':len(result['candidates']),'source_rows':len(rows)}))
