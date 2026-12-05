import math
from ocr.progress import ParseProgress, public_progress

def pages(*routes):return [{'route':r} for r in routes]

def test_eta_waits_for_each_remaining_route_and_excludes_cold_start():
    progress=ParseProgress(pages('native','hybrid','native','hybrid'),'sha','cuda')
    progress.observe('native',1,100)  # cold load, not throughput
    progress.observe('native',2,2)
    progress.observe('native',2,2)
    assert progress.snapshot(0)['eta']['status']=='calibrating'
    progress.observe('hybrid',1,100)
    progress.observe('hybrid',1,10)
    progress.observe('hybrid',1,10)
    eta=progress.snapshot(0)['eta']
    assert eta['status']=='estimated'
    assert 15<=eta['lower_seconds']<=16 and 28<=eta['upper_seconds']<=29
    assert progress.snapshot(4,'chunking')['eta']['status']=='complete'

def test_resume_does_not_treat_cached_pages_as_inference_samples():
    progress=ParseProgress(pages('native')*12,'sha','cuda')
    for _ in range(4):progress.observe('native',2,.001,cached=True)
    assert progress.snapshot(8)['eta']['status']=='calibrating'
    assert progress.snapshot(8)['eta']['observed_batches']==0

def test_recent_rates_adapt_and_unknown_remaining_route_does_not_get_fake_eta():
    progress=ParseProgress(pages('native')*30,'sha','cpu')
    for _ in range(12):progress.observe('native',1,2)
    assert len(progress.samples['native'])==11
    eta=progress.snapshot(10)['eta']
    assert eta['lower_seconds']==28 and eta['upper_seconds']==52
    unknown=ParseProgress(pages('unknown'),'sha','cpu')
    assert unknown.snapshot(0)['eta']['status']=='calibrating'

def test_eta_does_not_extrapolate_single_page_batch_overhead_to_full_batches():
    progress=ParseProgress(pages('native')*32,'sha','cuda')
    progress.observe('native',8,100)
    progress.observe('native',1,10);progress.observe('native',1,10)
    progress.observe('native',8,8);progress.observe('native',8,8)
    eta=progress.snapshot(16)['eta']
    assert eta['expected_seconds']==16
    assert eta['upper_seconds']<=21

def test_api_accepts_legacy_telemetry_but_drops_bad_eta_and_private_fields():
    base={'sha256':'sha','completed_pages':2,'total_pages':10,'phase':'extracting','device':'cuda'}
    assert public_progress(base,'sha')=={k:v for k,v in base.items() if k!='sha256'}
    assert public_progress(base,'different') is None
    assert public_progress({**base,'completed_pages':True},'sha') is None
    for bad in [math.nan,math.inf,-1,True]:
        result=public_progress({**base,'elapsed_seconds':bad,'eta':{'scope':'extraction','status':'estimated','lower_seconds':bad,'upper_seconds':100},'document_text':'not public'},'sha')
        assert 'eta' not in result and 'elapsed_seconds' not in result and 'document_text' not in result
    good={**base,'elapsed_seconds':12,'eta':{'scope':'extraction','status':'estimated','lower_seconds':20,'upper_seconds':60}}
    assert public_progress(good,'sha')['eta']['upper_seconds']==60
