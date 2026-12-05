function Get-ListenerBindingState {
    param([AllowNull()][object[]]$Listeners)
    $active=@($Listeners | Where-Object {$_ -ne $null})
    if(!$active.Count) {return 'stopped'}
    $nonLoopback=@($active | Where-Object {$_.LocalAddress -notin @('127.0.0.1','::1')})
    if($nonLoopback.Count) {return 'unsafe_bind'}
    return 'loopback'
}

function Test-LocalService {
    param(
        [Parameter(Mandatory)][ValidateRange(1,65535)][int]$Port,
        [Parameter(Mandatory)][ValidateSet('embedding','backend','admin','reranker')][string]$Kind,
        [ValidateRange(1,10)][int]$TimeoutSeconds=2
    )
    try {
        if($Kind -eq 'embedding') {
            $state=Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec $TimeoutSeconds
            return $state.model -eq 'BAAI/bge-m3' -and
                $state.revision -eq '5617a9f61b028005a4858fdac845db406aefb181' -and
                $state.dimension -eq 1024 -and $state.device_control_enabled -eq $true
        }
        if($Kind -eq 'admin') {
            $state=Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec $TimeoutSeconds
            return $state.status -eq 'ok' -and $state.service -eq 'document-admin'
        }
        if($Kind -eq 'reranker') {
            $state=Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec $TimeoutSeconds
            return $state.model -eq 'BAAI/bge-reranker-v2-m3' -and
                $state.revision -eq '953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e' -and
                $state.device -in @('cpu','cuda') -and $state.device_control_enabled -eq $true
        }
        $state=Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec $TimeoutSeconds
        $properties=$state.PSObject.Properties.Name
        return $state.status -eq 'ok' -and $state.model -and
            $properties -contains 'readiness' -and $properties -contains 'chat_ready' -and
            $properties -contains 'kb_ready' -and $properties -contains 'model_ready' -and
            $properties -contains 'model_state' -and $properties -contains 'retrieval_ready' -and
            $properties -contains 'retrieval_state'
    } catch {
        return $false
    }
}

function Get-BackendApiReadinessState {
    param([Parameter(Mandatory)][object]$Health)
    if($Health.chat_ready -eq $true) {
        return [pscustomobject]@{state='healthy';detail='API and chat are ready'}
    }
    $blockers=@()
    $reason=[string]$Health.not_ready_reason
    if($Health.kb_ready -eq $false) {
        if($reason -eq 'knowledge_state_unavailable') {$blockers+='knowledge_state_unavailable'}
        else {$blockers+='knowledge_base_unpublished'}
    }
    switch([string]$Health.model_state) {
        'not_loaded' {$blockers+='model_not_loaded'}
        'auth_error' {$blockers+='model_auth_error'}
        'unavailable' {$blockers+='model_unavailable'}
        default {if($Health.model_ready -eq $false){$blockers+='model_not_ready'}}
    }
    switch([string]$Health.retrieval_state) {
        'not_indexed' {$blockers+='knowledge_base_not_indexed'}
        'identity_mismatch' {$blockers+='retrieval_identity_mismatch'}
        'unavailable' {$blockers+='retrieval_unavailable'}
        'not_ready' {if($Health.kb_ready -eq $true){$blockers+='retrieval_not_ready'}}
        default {if($Health.retrieval_ready -eq $false -and $Health.retrieval_state -ne 'not_ready'){$blockers+='retrieval_not_ready'}}
    }
    if($reason -and $blockers -notcontains $reason) {$blockers+=$reason}
    if(!$blockers.Count) {$blockers+='unspecified'}
    $detail='API liveness is OK; chat is not ready ('+($blockers -join ', ')+')'
    return [pscustomobject]@{state='not_ready';detail=$detail}
}

function Wait-LocalServiceReady {
    param(
        [Parameter(Mandatory)][object]$Process,
        [Parameter(Mandatory)][ValidateRange(1,65535)][int]$Port,
        [Parameter(Mandatory)][ValidateSet('embedding','backend','admin','reranker')][string]$Kind,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$ServiceName,
        [ValidateRange(1,3600000)][int]$TimeoutMilliseconds=60000,
        [ValidateRange(0,10000)][int]$PollIntervalMilliseconds=1000
    )
    $timer=[Diagnostics.Stopwatch]::StartNew()
    while($timer.ElapsedMilliseconds -lt $TimeoutMilliseconds) {
        $remaining=[Math]::Max(1,$TimeoutMilliseconds-$timer.ElapsedMilliseconds)
        # The API health contract probes LM Studio with its own 2.5s bound and
        # reads PostgreSQL off-thread. Give that liveness request enough time
        # even when LM Studio is stopped; model readiness must not block API startup.
        $perProbeLimit=if($Kind -eq 'backend'){5}else{2}
        $probeTimeout=[int][Math]::Max(1,[Math]::Min($perProbeLimit,[Math]::Ceiling($remaining/1000.0)))
        if(Test-LocalService -Port $Port -Kind $Kind -TimeoutSeconds $probeTimeout) { return $true }
        if($Process.HasExited) { throw "$ServiceName exited during startup; inspect infra/runtime/$ServiceName.err.log" }
        $remaining=$TimeoutMilliseconds-$timer.ElapsedMilliseconds
        if($remaining -le 0) { break }
        $sleepMilliseconds=[int][Math]::Min($PollIntervalMilliseconds,$remaining)
        if($sleepMilliseconds -gt 0) { Start-Sleep -Milliseconds $sleepMilliseconds }
    }

    if(!$Process.HasExited) {
        try {
            # Kill the exact Process handle returned by Start-Process, never a
            # listener selected by port or a PID discovered independently.
            $Process.Kill()
            if(!$Process.WaitForExit(5000)) { throw 'launched process did not exit after Kill()' }
        } catch {
            throw "$ServiceName did not become ready and its launched process could not be stopped safely; inspect infra/runtime/$ServiceName.err.log"
        }
    }
    throw "$ServiceName did not become ready within $TimeoutMilliseconds ms; the process launched by this script was stopped. Inspect infra/runtime/$ServiceName.err.log"
}
