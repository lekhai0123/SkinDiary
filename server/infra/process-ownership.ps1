function Get-ProjectProcessIdentity {
    param([Parameter(Mandatory)][int]$ProcessId)
    $process = Get-CimInstance Win32_Process -Filter "ProcessId = $ProcessId" -ErrorAction SilentlyContinue
    if (!$process -or !$process.ExecutablePath -or !$process.CommandLine -or !$process.CreationDate) { return $null }
    $commandBytes = [Text.Encoding]::UTF8.GetBytes([string]$process.CommandLine)
    $sha = [Security.Cryptography.SHA256]::Create()
    try { $commandHash = [BitConverter]::ToString($sha.ComputeHash($commandBytes)).Replace('-', '').ToLowerInvariant() }
    finally { $sha.Dispose() }
    [pscustomobject]@{
        process_id = [int]$process.ProcessId
        executable = [IO.Path]::GetFullPath([string]$process.ExecutablePath)
        command_sha256 = $commandHash
        creation_ticks_utc = [long]$process.CreationDate.ToUniversalTime().Ticks
        command_line = [string]$process.CommandLine
    }
}

function Test-ExpectedProjectExecutable {
    param(
        [Parameter(Mandatory)][object]$Identity,
        [Parameter(Mandatory)][string]$ExpectedExecutable
    )
    $expected=[IO.Path]::GetFullPath($ExpectedExecutable)
    if($Identity.executable -ieq $expected){return $true}
    # Windows venv python.exe can be a small redirector. CIM reports the base
    # interpreter as the image path; prove the invoked venv path and its config.
    if(!(Test-Path -LiteralPath $expected) -or
       ([string]$Identity.command_line).IndexOf('"'+$expected+'"',[StringComparison]::OrdinalIgnoreCase) -lt 0){return $false}
    $scripts=Split-Path -Parent $expected
    $venv=Split-Path -Parent $scripts
    $config=Join-Path $venv 'pyvenv.cfg'
    if(!(Test-Path -LiteralPath $config)){return $false}
    $homeLine=Get-Content -LiteralPath $config | Where-Object {$_ -match '^\s*home\s*='} | Select-Object -First 1
    if(!$homeLine){return $false}
    $basePythonDirectory=[IO.Path]::GetFullPath(($homeLine -replace '^\s*home\s*=\s*','').Trim())
    return ([IO.Path]::GetDirectoryName([string]$Identity.executable) -ieq $basePythonDirectory)
}

function Register-ProjectProcess {
    param(
        [Parameter(Mandatory)][string]$Service,
        [Parameter(Mandatory)][int]$ProcessId,
        [Parameter(Mandatory)][string]$ExpectedExecutable,
        [Parameter(Mandatory)][string]$CommandPattern,
        [Parameter(Mandatory)][string]$RuntimeDirectory
    )
    $identity = Get-ProjectProcessIdentity -ProcessId $ProcessId
    if (!$identity -or !(Test-ExpectedProjectExecutable -Identity $identity -ExpectedExecutable $ExpectedExecutable) -or $identity.command_line -notmatch $CommandPattern) {
        Write-Warning "Could not verify ownership metadata for $Service; safe stop will leave it running."
        return $false
    }
    $record = [ordered]@{
        schema_version = 1
        service = $Service
        project_root = [IO.Path]::GetFullPath((Split-Path $PSScriptRoot -Parent))
        process_id = $identity.process_id
        executable = $identity.executable
        expected_python = [IO.Path]::GetFullPath($ExpectedExecutable)
        command_sha256 = $identity.command_sha256
        creation_ticks_utc = $identity.creation_ticks_utc
    }
    $target = Join-Path $RuntimeDirectory "$Service.owner.json"
    $temporary = "$target.$([guid]::NewGuid().ToString('N')).tmp"
    try {
        $record | ConvertTo-Json -Compress | Set-Content -LiteralPath $temporary -Encoding ascii
        Move-Item -LiteralPath $temporary -Destination $target -Force
    } finally { Remove-Item -LiteralPath $temporary -ErrorAction SilentlyContinue }
    return $true
}

function Register-ProjectListener {
    param(
        [Parameter(Mandatory)][ValidateRange(1,65535)][int]$Port,
        [Parameter(Mandatory)][string]$Service,
        [Parameter(Mandatory)][string]$ExpectedExecutable,
        [Parameter(Mandatory)][string]$CommandPattern,
        [Parameter(Mandatory)][string]$RuntimeDirectory
    )
    $listeners=@(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique)
    if($listeners.Count -ne 1) {
        throw "Cannot register $Service safely: expected one listener on port $Port, found $($listeners.Count)."
    }
    $listenerId=[int]$listeners[0]
    if(!(Register-ProjectProcess -Service $Service -ProcessId $listenerId -ExpectedExecutable $ExpectedExecutable -CommandPattern $CommandPattern -RuntimeDirectory $RuntimeDirectory)) {
        throw "Cannot register $Service safely: PID $listenerId on port $Port does not match the expected executable and command."
    }
    return $listenerId
}

function Register-ProjectLaunchedProcess {
    param(
        [Parameter(Mandatory)][ValidateRange(1,2147483647)][int]$LauncherProcessId,
        [Parameter(Mandatory)][string]$Service,
        [Parameter(Mandatory)][string]$ExpectedExecutable,
        [Parameter(Mandatory)][string]$CommandPattern,
        [Parameter(Mandatory)][string]$RuntimeDirectory
    )
    # Some Windows Python launchers return a short-lived/parent PID from
    # Start-Process while the actual worker runs in a child process.
    $children=@(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
        [int]$_.ParentProcessId -eq $LauncherProcessId -and $_.CommandLine -match $CommandPattern
    })
    if($children.Count -gt 1) {
        throw "Cannot register $Service safely: launcher PID $LauncherProcessId has multiple matching child processes."
    }
    $targetId=if($children.Count -eq 1){[int]$children[0].ProcessId}else{$LauncherProcessId}
    if(!(Register-ProjectProcess -Service $Service -ProcessId $targetId -ExpectedExecutable $ExpectedExecutable -CommandPattern $CommandPattern -RuntimeDirectory $RuntimeDirectory)) {
        throw "Cannot register $Service safely: launched PID $targetId does not match the expected executable and command."
    }
    return $targetId
}

function Test-ProjectProcessOwnership {
    param(
        [Parameter(Mandatory)][string]$RecordPath,
        [Parameter(Mandatory)][string]$Service,
        [Parameter(Mandatory)][string]$ExpectedExecutable,
        [Parameter(Mandatory)][string]$CommandPattern
    )
    try { $record = Get-Content -LiteralPath $RecordPath -Raw | ConvertFrom-Json }
    catch { return [pscustomobject]@{ owned = $false; reason = 'ownership_record_unreadable'; process_id = $null } }
    $projectRoot = [IO.Path]::GetFullPath((Split-Path $PSScriptRoot -Parent))
    if ($record.schema_version -ne 1 -or $record.service -cne $Service -or
        [IO.Path]::GetFullPath([string]$record.project_root) -ine $projectRoot -or
        ([string]$record.expected_python -and [IO.Path]::GetFullPath([string]$record.expected_python) -ine [IO.Path]::GetFullPath($ExpectedExecutable)) -or
        [int]$record.process_id -le 0) {
        return [pscustomobject]@{ owned = $false; reason = 'ownership_record_mismatch'; process_id = $record.process_id }
    }
    $identity = Get-ProjectProcessIdentity -ProcessId ([int]$record.process_id)
    if (!$identity) { return [pscustomobject]@{ owned = $false; reason = 'process_missing'; process_id = [int]$record.process_id } }
    $invokedPython=if($record.expected_python){[string]$record.expected_python}else{[string]$ExpectedExecutable}
    $matches = $identity.executable -ieq [string]$record.executable -and
        (Test-ExpectedProjectExecutable -Identity $identity -ExpectedExecutable $invokedPython) -and
        $identity.command_sha256 -ceq [string]$record.command_sha256 -and
        $identity.creation_ticks_utc -eq [long]$record.creation_ticks_utc -and
        $identity.command_line -match $CommandPattern
    if (!$matches) { return [pscustomobject]@{ owned = $false; reason = 'process_identity_mismatch'; process_id = $identity.process_id } }
    return [pscustomobject]@{ owned = $true; reason = 'verified'; process_id = $identity.process_id }
}
