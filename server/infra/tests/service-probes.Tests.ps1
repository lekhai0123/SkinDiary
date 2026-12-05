Describe 'Launcher service readiness probes' {
    BeforeEach {
        . (Join-Path $PSScriptRoot '..\service-probes.ps1')
    }

    It 'distinguishes loopback-only listeners from network-exposed and absent listeners' {
        (Get-ListenerBindingState @([pscustomobject]@{LocalAddress='127.0.0.1'})) | Should Be 'loopback'
        (Get-ListenerBindingState @([pscustomobject]@{LocalAddress='::1'})) | Should Be 'loopback'
        (Get-ListenerBindingState @([pscustomobject]@{LocalAddress='127.0.0.1'},[pscustomobject]@{LocalAddress='0.0.0.0'})) | Should Be 'unsafe_bind'
        (Get-ListenerBindingState @()) | Should Be 'stopped'
    }

    It 'accepts only the pinned BGE-M3 embedding identity and dimension' {
        Mock Invoke-RestMethod {
            [pscustomobject]@{
                model = 'BAAI/bge-m3'
                revision = '5617a9f61b028005a4858fdac845db406aefb181'
                dimension = 1024
                device_control_enabled = $true
            }
        }
        (Test-LocalService -Port 8766 -Kind embedding) | Should Be $true

        Mock Invoke-RestMethod { [pscustomobject]@{ model='wrong'; revision='wrong'; dimension=3 } }
        (Test-LocalService -Port 8766 -Kind embedding) | Should Be $false

        Mock Invoke-RestMethod { [pscustomobject]@{model='BAAI/bge-m3';revision='5617a9f61b028005a4858fdac845db406aefb181';dimension=1024;device_control_enabled=$false} }
        (Test-LocalService -Port 8766 -Kind embedding) | Should Be $false
    }

    It 'accepts the current backend health contract' {
        Mock Invoke-RestMethod {
            [pscustomobject]@{
                status = 'ok'
                model = 'gemma-4-e2b-it'
                readiness = 'ready'
                chat_ready = $false
                kb_ready = $true
                model_ready = $true
                model_state = 'loaded'
                retrieval_ready = $false
                retrieval_state = 'unavailable'
            }
        }
        (Test-LocalService -Port 8765 -Kind backend) | Should Be $true
    }

    It 'rejects a backend health contract that omits retrieval readiness' {
        Mock Invoke-RestMethod {
            [pscustomobject]@{
                status='ok'; model='gemma-4-e2b-it'; readiness='ready'; chat_ready=$true
                kb_ready=$true; model_ready=$true; model_state='loaded'
            }
        }
        (Test-LocalService -Port 8765 -Kind backend) | Should Be $false
    }

    It 'reports a live API whose model or KB is not ready as not_ready' {
        $state=Get-BackendApiReadinessState ([pscustomobject]@{
            status='ok'; chat_ready=$false; not_ready_reason='model_not_loaded'
        })
        $state.state | Should Be 'not_ready'
        $state.detail | Should Match 'model_not_loaded'
    }

    It 'reports every current backend readiness blocker instead of masking model auth behind an unpublished KB' {
        $state=Get-BackendApiReadinessState ([pscustomobject]@{
            status='ok'; chat_ready=$false; kb_ready=$false; model_ready=$false; model_state='unavailable'
            retrieval_ready=$false; retrieval_state='not_ready'; not_ready_reason='knowledge_base_unpublished'
        })
        $state.state | Should Be 'not_ready'
        $state.detail | Should Match 'knowledge_base_unpublished'
        $state.detail | Should Match 'model_unavailable'
    }

    It 'reports rejected LM Studio authentication distinctly from an unavailable model server' {
        $state=Get-BackendApiReadinessState ([pscustomobject]@{
            status='ok'; chat_ready=$false; kb_ready=$false; model_ready=$false; model_state='auth_error'
            retrieval_ready=$false; retrieval_state='not_ready'; not_ready_reason='knowledge_base_unpublished'
        })
        $state.state | Should Be 'not_ready'
        $state.detail | Should Match 'model_auth_error'
        $state.detail | Should Match 'knowledge_base_unpublished'
    }

    It 'reports chat-ready API as healthy' {
        $state=Get-BackendApiReadinessState ([pscustomobject]@{status='ok';chat_ready=$true})
        $state.state | Should Be 'healthy'
    }

    It 'accepts only the document admin health identity' {
        Mock Invoke-RestMethod { [pscustomobject]@{ status='ok'; service='document-admin' } }
        (Test-LocalService -Port 8767 -Kind admin) | Should Be $true

        Mock Invoke-RestMethod { [pscustomobject]@{ status='ok'; service='other-service' } }
        (Test-LocalService -Port 8767 -Kind admin) | Should Be $false
    }

    It 'accepts the pinned reranker identity on CPU or CUDA' {
        Mock Invoke-RestMethod {
            [pscustomobject]@{
                model = 'BAAI/bge-reranker-v2-m3'
                revision = '953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e'
                device = 'cuda'
                device_control_enabled = $true
            }
        }
        (Test-LocalService -Port 8768 -Kind reranker) | Should Be $true

        Mock Invoke-RestMethod {
            [pscustomobject]@{
                model = 'BAAI/bge-reranker-v2-m3'
                revision = '953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e'
                device = 'cpu'
                device_control_enabled = $true
            }
        }
        (Test-LocalService -Port 8768 -Kind reranker) | Should Be $true

        Mock Invoke-RestMethod { [pscustomobject]@{ model='BAAI/bge-reranker-v2-m3'; revision='953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e'; device='mps' } }
        (Test-LocalService -Port 8768 -Kind reranker) | Should Be $false

        Mock Invoke-RestMethod { [pscustomobject]@{ model='BAAI/bge-reranker-v2-m3'; revision='wrong'; device='cpu' } }
        (Test-LocalService -Port 8768 -Kind reranker) | Should Be $false
    }

    It 'rejects an old backend health payload without readiness fields' {
        Mock Invoke-RestMethod { [pscustomobject]@{ status='ok'; model='gemma-4-e2b-it'; kb_ready=$false } }
        (Test-LocalService -Port 8765 -Kind backend) | Should Be $false
    }

    It 'treats an unavailable service as not ready without propagating the probe exception' {
        Mock Invoke-RestMethod { throw 'synthetic unavailable service' }
        (Test-LocalService -Port 8765 -Kind backend) | Should Be $false
    }

    It 'stops only the launched process handle when readiness times out' {
        $process=[pscustomobject]@{ HasExited=$false; KillCalls=0; WaitCalls=0 }
        $process | Add-Member ScriptMethod Kill { $this.KillCalls++; $this.HasExited=$true }
        $process | Add-Member ScriptMethod WaitForExit { param($milliseconds) $this.WaitCalls++; return $this.HasExited }
        Mock Invoke-RestMethod { [pscustomobject]@{ model='wrong'; revision='wrong'; dimension=3 } }
        Mock Start-Sleep { }

        { Wait-LocalServiceReady -Process $process -Port 8766 -Kind embedding -ServiceName 'fixture' -TimeoutMilliseconds 20 -PollIntervalMilliseconds 0 } | Should Throw

        $process.KillCalls | Should Be 1
        $process.WaitCalls | Should Be 1
    }

    It 'does not stop a launched process that becomes ready' {
        $process=[pscustomobject]@{ HasExited=$false; KillCalls=0; WaitCalls=0 }
        $process | Add-Member ScriptMethod Kill { $this.KillCalls++; $this.HasExited=$true }
        $process | Add-Member ScriptMethod WaitForExit { param($milliseconds) $this.WaitCalls++; return $this.HasExited }
        Mock Invoke-RestMethod {
            [pscustomobject]@{
                model = 'BAAI/bge-m3'
                revision = '5617a9f61b028005a4858fdac845db406aefb181'
                dimension = 1024
                device_control_enabled = $true
            }
        }

        (Wait-LocalServiceReady -Process $process -Port 8766 -Kind embedding -ServiceName 'fixture' -TimeoutMilliseconds 100) | Should Be $true
        $process.KillCalls | Should Be 0
    }

    It 'allows the backend liveness probe to outlast its bounded LM Studio readiness check' {
        $process=[pscustomobject]@{ HasExited=$false; KillCalls=0; WaitCalls=0 }
        $process | Add-Member ScriptMethod Kill { $this.KillCalls++; $this.HasExited=$true }
        $process | Add-Member ScriptMethod WaitForExit { param($milliseconds) $this.WaitCalls++; return $this.HasExited }
        Mock Invoke-RestMethod {
            param($Uri,$TimeoutSec)
            if($TimeoutSec -lt 5){throw 'synthetic health response exceeded a 2s outer timeout'}
            [pscustomobject]@{
                status='ok';model='gemma-4-e2b-it';readiness='not_ready';chat_ready=$false
                kb_ready=$false;model_ready=$false;model_state='unavailable'
                retrieval_ready=$false;retrieval_state='not_ready'
            }
        }

        (Wait-LocalServiceReady -Process $process -Port 8765 -Kind backend -ServiceName 'backend' -TimeoutMilliseconds 10000 -PollIntervalMilliseconds 0) | Should Be $true
        $process.KillCalls | Should Be 0
    }

    It 'does not issue a second stop when the launched process exits during startup' {
        $process=[pscustomobject]@{ HasExited=$true; KillCalls=0; WaitCalls=0 }
        $process | Add-Member ScriptMethod Kill { $this.KillCalls++; $this.HasExited=$true }
        $process | Add-Member ScriptMethod WaitForExit { param($milliseconds) $this.WaitCalls++; return $this.HasExited }
        Mock Invoke-RestMethod { [pscustomobject]@{ model='wrong'; revision='wrong'; dimension=3 } }

        { Wait-LocalServiceReady -Process $process -Port 8766 -Kind embedding -ServiceName 'fixture' -TimeoutMilliseconds 100 } | Should Throw
        $process.KillCalls | Should Be 0
    }
}
