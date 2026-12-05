from types import SimpleNamespace
import subprocess
from resource_monitor import ResourceMonitor, gpu_metrics


def test_monitor_samples_cpu_interval_and_caches_hardware_reads():
    times=[0]
    calls=[]
    class System:
        def cpu_percent(self,interval=None): calls.append('cpu');return 41.5
        def virtual_memory(self): return SimpleNamespace(total=1024,available=256)
    def run(args,**options):
        calls.append('gpu')
        assert options['timeout']==2 and options['check'] is True
        return SimpleNamespace(stdout='GTX 1080 Ti, 62, 2048, 11264\n')
    monitor=ResourceMonitor(System(),run,lambda:times[0])
    first=monitor.sample()
    assert first['cpu']['utilization_percent'] is None
    assert first['ram']=={'total_bytes':1024,'used_bytes':768,'utilization_percent':75.0}
    assert first['gpu']['devices'][0]['memory_used_bytes']==2048*1024**2
    assert monitor.sample() is first and calls==['cpu','gpu']
    times[0]=5
    assert monitor.sample()['cpu']['utilization_percent']==41.5
    assert calls==['cpu','gpu','cpu','gpu']


def test_gpu_unavailable_and_unsupported_metrics_are_not_zero():
    for error in [FileNotFoundError(),subprocess.TimeoutExpired('nvidia-smi',2),subprocess.CalledProcessError(1,'nvidia-smi')]:
        def fail(*args,**kwargs): raise error
        assert gpu_metrics(fail)=={'status':'unavailable','devices':[]}
    result=gpu_metrics(lambda *args,**kwargs:SimpleNamespace(stdout='GTX 1080 Ti, [N/A], N/A, 11264\n'))
    device=result['devices'][0]
    assert device['utilization_percent'] is None and device['memory_used_bytes'] is None
    assert device['memory_total_bytes']==11264*1024**2


def test_gpu_malformed_output_is_unavailable():
    assert gpu_metrics(lambda *args,**kwargs:SimpleNamespace(stdout='not,csv\n'))['status']=='unavailable'
