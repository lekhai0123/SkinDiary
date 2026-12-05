Describe 'Project process ownership metadata' {
    BeforeEach {
        . (Join-Path $PSScriptRoot '..\process-ownership.ps1')
        $script:FixtureProcess = [pscustomobject]@{
            ProcessId = 24680
            ParentProcessId = 100
            ExecutablePath = 'C:\fixture\python.exe'
            CommandLine = '"C:\fixture\python.exe" -m uvicorn app:app --port 8765 --no-access-log'
            CreationDate = [datetime]::SpecifyKind([datetime]'2026-10-21T10:00:00',[DateTimeKind]::Utc)
        }
        $script:StopCalls = 0
        Mock Get-CimInstance { $script:FixtureProcess }
        Mock Stop-Process { $script:StopCalls++ }
    }

    It 'registers only a matching executable and command, then verifies the same process identity' {
        $runtime = Join-Path $TestDrive 'runtime'
        New-Item -ItemType Directory -Path $runtime -Force | Out-Null
        $python = 'C:\fixture\python.exe'
        $pattern = '-m\s+uvicorn.*--port\s+8765'

        Register-ProjectProcess -Service 'backend' -ProcessId 24680 -ExpectedExecutable $python -CommandPattern $pattern -RuntimeDirectory $runtime | Should Be $true
        $record = Join-Path $runtime 'backend.owner.json'
        (Test-ProjectProcessOwnership -RecordPath $record -Service 'backend' -ExpectedExecutable $python -CommandPattern $pattern).owned | Should Be $true
    }

    It 'rejects a changed command line even when the PID and executable still match' {
        $runtime = Join-Path $TestDrive 'runtime'
        New-Item -ItemType Directory -Path $runtime -Force | Out-Null
        $python = 'C:\fixture\python.exe'
        $pattern = '-m\s+uvicorn.*--port\s+8765'
        Register-ProjectProcess -Service 'backend' -ProcessId 24680 -ExpectedExecutable $python -CommandPattern $pattern -RuntimeDirectory $runtime | Out-Null
        $script:FixtureProcess.CommandLine = '"C:\fixture\python.exe" -m uvicorn other:app --port 8765'

        (Test-ProjectProcessOwnership -RecordPath (Join-Path $runtime 'backend.owner.json') -Service 'backend' -ExpectedExecutable $python -CommandPattern $pattern).owned | Should Be $false
    }

    It 'rejects an unexpected service or executable without stopping anything' {
        $runtime = Join-Path $TestDrive 'runtime'
        New-Item -ItemType Directory -Path $runtime -Force | Out-Null
        Register-ProjectProcess -Service 'backend' -ProcessId 24680 -ExpectedExecutable 'C:\fixture\python.exe' -CommandPattern 'uvicorn' -RuntimeDirectory $runtime | Out-Null

        (Test-ProjectProcessOwnership -RecordPath (Join-Path $runtime 'backend.owner.json') -Service 'admin' -ExpectedExecutable 'C:\fixture\python.exe' -CommandPattern 'uvicorn').owned | Should Be $false
        $script:StopCalls | Should Be 0
    }

    It 'rejects a reused PID whose process creation time changed' {
        $runtime = Join-Path $TestDrive 'runtime'
        New-Item -ItemType Directory -Path $runtime -Force | Out-Null
        $python = 'C:\fixture\python.exe'
        $pattern = '-m\s+uvicorn.*--port\s+8765'
        Register-ProjectProcess -Service 'backend' -ProcessId 24680 -ExpectedExecutable $python -CommandPattern $pattern -RuntimeDirectory $runtime | Out-Null
        $script:FixtureProcess.CreationDate = [datetime]::SpecifyKind([datetime]'2026-10-21T10:00:01',[DateTimeKind]::Utc)

        (Test-ProjectProcessOwnership -RecordPath (Join-Path $runtime 'backend.owner.json') -Service 'backend' -ExpectedExecutable $python -CommandPattern $pattern).owned | Should Be $false
    }

    It 'recognizes a Windows venv redirector only when its invocation and pyvenv configuration match' {
        $venv=Join-Path $TestDrive 'project-venv'
        $scripts=Join-Path $venv 'Scripts'
        New-Item -ItemType Directory -Path $scripts -Force | Out-Null
        $expected=Join-Path $scripts 'python.exe'
        [IO.File]::WriteAllText($expected,'fixture')
        [IO.File]::WriteAllText((Join-Path $venv 'pyvenv.cfg'),'home = C:\fixture')
        $identity=[pscustomobject]@{executable='C:\fixture\python.exe';command_line='"'+$expected+'" -m uvicorn app:app --port 8765'}

        (Test-ExpectedProjectExecutable -Identity $identity -ExpectedExecutable $expected) | Should Be $true
        $identity.command_line='"C:\fixture\python.exe" -m uvicorn app:app --port 8765'
        (Test-ExpectedProjectExecutable -Identity $identity -ExpectedExecutable $expected) | Should Be $false
    }

    It 'records the process that owns the listening port rather than the launcher PID' {
        $runtime = Join-Path $TestDrive ([guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $runtime -Force | Out-Null
        $script:FixtureProcess.ProcessId = 24681
        Mock Get-NetTCPConnection { @([pscustomobject]@{ OwningProcess = 24681 }) }

        Register-ProjectListener -Port 8765 -Service 'backend' -ExpectedExecutable 'C:\fixture\python.exe' -CommandPattern '-m\s+uvicorn.*--port\s+8765' -RuntimeDirectory $runtime | Should Be 24681

        $record = Get-Content (Join-Path $runtime 'backend.owner.json') -Raw | ConvertFrom-Json
        $record.process_id | Should Be 24681
        (Test-ProjectProcessOwnership -RecordPath (Join-Path $runtime 'backend.owner.json') -Service 'backend' -ExpectedExecutable 'C:\fixture\python.exe' -CommandPattern '-m\s+uvicorn.*--port\s+8765').owned | Should Be $true
    }

    It 'refuses to register an ambiguous port with multiple listener processes' {
        $runtime = Join-Path $TestDrive ([guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $runtime -Force | Out-Null
        Mock Get-NetTCPConnection { @([pscustomobject]@{ OwningProcess = 24680 }, [pscustomobject]@{ OwningProcess = 24681 }) }

        { Register-ProjectListener -Port 8765 -Service 'backend' -ExpectedExecutable 'C:\fixture\python.exe' -CommandPattern '-m\s+uvicorn.*--port\s+8765' -RuntimeDirectory $runtime } | Should Throw
        (Test-Path (Join-Path $runtime 'backend.owner.json')) | Should Be $false
    }

    It 'records a matching child process when the Windows launcher returns its parent PID' {
        $runtime = Join-Path $TestDrive ([guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $runtime -Force | Out-Null
        $script:FixtureProcess.ProcessId = 24681
        $script:FixtureProcess.ParentProcessId = 24680
        $script:FixtureProcess.CommandLine = '"C:\fixture\python.exe" admin_worker.py'
        Mock Get-CimInstance { @($script:FixtureProcess) }

        Register-ProjectLaunchedProcess -LauncherProcessId 24680 -Service 'admin-worker' -ExpectedExecutable 'C:\fixture\python.exe' -CommandPattern 'admin_worker\.py' -RuntimeDirectory $runtime | Should Be 24681
        $record = Get-Content (Join-Path $runtime 'admin-worker.owner.json') -Raw | ConvertFrom-Json
        $record.process_id | Should Be 24681
    }
}
