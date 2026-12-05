$ErrorActionPreference='Continue'
$runtime=Join-Path $PSScriptRoot 'runtime'
. (Join-Path $PSScriptRoot 'service-probes.ps1')
. (Join-Path $PSScriptRoot 'process-ownership.ps1')

function Get-PortListeners([int]$port) {
    return @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
}

function Test-Listener([int]$port) {
    return (Get-ListenerBindingState (Get-PortListeners $port)) -ne 'stopped'
}

function Get-HttpState([string]$name,[int]$port,[string]$path,[scriptblock]$check,[string]$expectedPython) {
    $connections=Get-PortListeners $port
    $binding=Get-ListenerBindingState $connections
    if($binding -eq 'stopped') { return [pscustomobject]@{service=$name;port=$port;state='stopped';detail='Không có listener localhost'} }
    if($binding -eq 'unsafe_bind') { return [pscustomobject]@{service=$name;port=$port;state='unsafe_bind';detail='Listener không giới hạn ở loopback'} }
    if($expectedPython) {
        $connection=$connections | Select-Object -First 1
        $process=if($connection){Get-CimInstance Win32_Process -Filter "ProcessId = $($connection.OwningProcess)" -ErrorAction SilentlyContinue}
        $identity=if($process){Get-ProjectProcessIdentity -ProcessId ([int]$process.ProcessId)}
        if(!$identity -or !(Test-ExpectedProjectExecutable -Identity $identity -ExpectedExecutable $expectedPython)) {
            return [pscustomobject]@{service=$name;port=$port;state='stale_or_wrong';detail='Listener chạy sai Python environment'}
        }
    }
    try {
        $response=Invoke-RestMethod -Uri "http://127.0.0.1:$port$path" -TimeoutSec 3
        if(& $check $response) {
            if($name -eq 'backend-api') {
                $assessment=Get-BackendApiReadinessState $response
                return [pscustomobject]@{service=$name;port=$port;state=$assessment.state;detail=$assessment.detail}
            }
            return [pscustomobject]@{service=$name;port=$port;state='healthy';detail='Health contract/identity đúng'}
        }
        return [pscustomobject]@{service=$name;port=$port;state='stale_or_wrong';detail='Listener có phản hồi nhưng sai contract/identity'}
    } catch {
        return [pscustomobject]@{service=$name;port=$port;state='unhealthy';detail='Listener không trả health hợp lệ'}
    }
}

$services=@()
$embeddingPython=Join-Path $PSScriptRoot '../embedding/.venv/Scripts/python.exe'
$embeddingConfig=Join-Path $runtime 'embedding-runtime.json'
if(Test-Path -LiteralPath $embeddingConfig) {
    try {$embeddingPython=[string](Get-Content -LiteralPath $embeddingConfig -Raw | ConvertFrom-Json).python} catch {$embeddingPython=''}
}
$backendPython=Join-Path $PSScriptRoot '../../.venv/Scripts/python.exe'
$services+=Get-HttpState 'embedding' 8766 '/health' {
    param($s) $s.model -eq 'BAAI/bge-m3' -and $s.revision -eq '5617a9f61b028005a4858fdac845db406aefb181' -and $s.dimension -eq 1024 -and $s.device_control_enabled -eq $true
} $embeddingPython
$services+=Get-HttpState 'backend-api' 8765 '/api/health' {
    param($s) $names=$s.PSObject.Properties.Name; $s.status -eq 'ok' -and $s.model -and
        $names -contains 'readiness' -and $names -contains 'chat_ready' -and
        $names -contains 'kb_ready' -and $names -contains 'model_ready' -and $names -contains 'model_state' -and
        $names -contains 'retrieval_ready' -and $names -contains 'retrieval_state'
} $backendPython
$services+=Get-HttpState 'document-admin' 8767 '/health' {
    param($s) $s.status -eq 'ok' -and $s.service -eq 'document-admin'
} $backendPython

$rerankerConfig=Join-Path $runtime 'reranker-runtime.json'
if(Test-Path -LiteralPath $rerankerConfig) {
    try {
        $settings=Get-Content -LiteralPath $rerankerConfig -Raw | ConvertFrom-Json
        if($settings.enabled) {
            $services+=Get-HttpState 'reranker' 8768 '/health' {
                param($s) $s.model -eq 'BAAI/bge-reranker-v2-m3' -and $s.revision -eq '953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e' -and $s.device -in @('cpu','cuda') -and $s.device_control_enabled -eq $true
            } ([string]$settings.python)
        } else { $services+= [pscustomobject]@{service='reranker';port=8768;state='disabled';detail='Tắt trong cấu hình local'} }
    } catch { $services+= [pscustomobject]@{service='reranker';port=8768;state='invalid_config';detail='Không đọc được cấu hình runtime'} }
} else { $services+= [pscustomobject]@{service='reranker';port=8768;state='not_configured';detail='Chưa cấu hình reranker'} }

$ocrPython=Join-Path $PSScriptRoot '../ocr/.env/python.exe'
$ocrConfig=Join-Path $runtime 'ocr-runtime.json'
if(Test-Path -LiteralPath $ocrConfig) {
    try {$ocrPython=[string](Get-Content -LiteralPath $ocrConfig -Raw | ConvertFrom-Json).python} catch {$ocrPython=''}
}
$workerOwner=Join-Path $runtime 'admin-worker.owner.json'
$workerPidFile=Join-Path $runtime 'admin-worker.pid'
$workerProcesses=@(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
    $_.CommandLine -match 'admin_worker\.py'
})
$workerState='stopped'
$workerDetail='Không có tiến trình trích xuất tài liệu'
if($workerProcesses.Count) {
    if($ocrPython -and (Test-Path -LiteralPath $ocrPython) -and (Test-Path -LiteralPath $workerOwner)) {
        $workerIdentity=Test-ProjectProcessOwnership -RecordPath $workerOwner -Service 'admin-worker' -ExpectedExecutable $ocrPython -CommandPattern 'admin_worker\.py'
        if($workerIdentity.owned) {
            $workerState='running'
            $workerDetail="Worker đang chạy · PID $($workerIdentity.process_id)"
        } else {
            $workerState='stale_or_wrong'
            $workerDetail='Có worker nhưng không xác minh được quyền quản lý'
        }
    } else {
        $workerState='stale_or_wrong'
        $workerDetail='Có worker legacy hoặc chưa có bản ghi sở hữu'
    }
} elseif(Test-Path -LiteralPath $workerPidFile) {
    $workerState='stale_or_wrong'
    $workerDetail='Còn PID file nhưng không tìm thấy worker'
}
$services += [pscustomobject]@{service='admin-worker';port=$null;state=$workerState;detail=$workerDetail}

foreach($item in @(@{name='postgresql';port=54329},@{name='qdrant';port=6333},@{name='lm-studio';port=1234})) {
    $binding=Get-ListenerBindingState (Get-PortListeners $item.port)
    $state=switch($binding){'loopback'{'listening'}'unsafe_bind'{'unsafe_bind'}default{'stopped'}}
    $detail=if($binding -eq 'loopback'){'Listener chỉ bind loopback'}elseif($binding -eq 'unsafe_bind'){'Listener không giới hạn ở loopback'}else{'Không có listener localhost'}
    $services+= [pscustomobject]@{service=$item.name;port=$item.port;state=$state;detail=$detail}
}

$bad=@($services | Where-Object {$_.state -in @('stopped','unsafe_bind','stale_or_wrong','unhealthy','invalid_config','not_ready')})
[pscustomobject]@{sampled_at=(Get-Date).ToString('o');overall=$(if($bad.Count){'attention_required'}else{'services_present'});services=$services} | ConvertTo-Json -Depth 4
if($bad.Count){exit 2}
