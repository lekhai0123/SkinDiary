Describe 'Local model-control token' {
    BeforeEach {
        . (Join-Path $PSScriptRoot '..\model-control.ps1')
    }

    It 'creates and reuses a random 256-bit local token without printing it elsewhere' {
        $runtime=Join-Path $TestDrive 'runtime'
        $first=Get-ProjectModelControlToken -RuntimeDirectory $runtime
        $second=Get-ProjectModelControlToken -RuntimeDirectory $runtime
        $first | Should Match '^[0-9a-f]{64}$'
        $second | Should Be $first
        [System.IO.File]::ReadAllText((Join-Path $runtime 'model-control-token')) | Should Be $first
    }

    It 'rejects an existing malformed token instead of regenerating silently' {
        $runtime=Join-Path $TestDrive 'broken-runtime'
        New-Item -ItemType Directory -Path $runtime | Out-Null
        [System.IO.File]::WriteAllText((Join-Path $runtime 'model-control-token'),'short')
        { Get-ProjectModelControlToken -RuntimeDirectory $runtime } | Should Throw
    }
}
