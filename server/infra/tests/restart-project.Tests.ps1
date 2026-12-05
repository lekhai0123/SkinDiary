Describe 'Restart project preflight safety' {
    BeforeEach {
        $script:RestartScript = Join-Path $PSScriptRoot '..\restart-project.ps1'
        . (Join-Path $PSScriptRoot '..\process-ownership.ps1')
        $script:ObservedPorts = @()
        $script:ObservedExecutables = @()
        Mock Get-NetTCPConnection {
            $script:ObservedPorts += @($LocalPort | ForEach-Object { [int]$_ })
            @()
        }
        Mock Get-CimInstance { @() }
        Mock Stop-Process { }
    }

    It 'accepts empty managed ports under WhatIf without changing processes' {
        & $script:RestartScript -WhatIf | Out-Null

        Assert-MockCalled Stop-Process -Times 0 -Exactly -ErrorAction SilentlyContinue
    }

    It 'refuses an unowned or stale listener before any stop action' {
        Mock Get-NetTCPConnection {
            $script:ObservedPorts += @($LocalPort | ForEach-Object { [int]$_ })
            if(@($LocalPort) -contains [uint16]8766) { [pscustomobject]@{ OwningProcess = 9911 } }
        }

        { & $script:RestartScript -WhatIf } | Should Throw

        Assert-MockCalled Stop-Process -Times 0 -Exactly -ErrorAction SilentlyContinue
    }

    It 'refuses multiple listeners on one managed port' {
        Mock Get-NetTCPConnection {
            if(@($LocalPort) -contains [uint16]8766) {
                @([pscustomobject]@{ OwningProcess = 9911 }, [pscustomobject]@{ OwningProcess = 9912 })
            }
        }

        { & $script:RestartScript -WhatIf } | Should Throw

        Assert-MockCalled Stop-Process -Times 0 -Exactly -ErrorAction SilentlyContinue
    }

    It 'resolves the backend virtual environment from the server root for restart ownership checks' {
        $restartSource = Get-Content $script:RestartScript -Raw
        $stopSource = Get-Content (Join-Path (Split-Path -Parent $script:RestartScript) 'stop-project.ps1') -Raw

        $restartSource | Should Match '\$backendPython=Join-Path \$serverRoot ''\.\./\.venv/Scripts/python\.exe'''
        $stopSource | Should Match '\$backendPython=Join-Path \$serverRoot ''\.\./\.venv/Scripts/python\.exe'''
    }
}
