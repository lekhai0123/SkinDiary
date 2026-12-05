function Get-ProjectModelControlToken {
    param([string]$RuntimeDirectory)
    if(!$RuntimeDirectory){$RuntimeDirectory=Join-Path $PSScriptRoot 'runtime'}
    $runtime=$RuntimeDirectory
    if(!(Test-Path -LiteralPath $runtime)){New-Item -ItemType Directory -Path $runtime -Force | Out-Null}
    $path=Join-Path $runtime 'model-control-token'
    if(!(Test-Path -LiteralPath $path)){
        $bytes=New-Object byte[] 32
        $generator=[System.Security.Cryptography.RandomNumberGenerator]::Create()
        try {$generator.GetBytes($bytes);$token=[BitConverter]::ToString($bytes).Replace('-','').ToLowerInvariant()}
        finally {$generator.Dispose()}
        [System.IO.File]::WriteAllText($path,$token,[System.Text.Encoding]::ASCII)
    }
    $token=[System.IO.File]::ReadAllText($path,[System.Text.Encoding]::ASCII).Trim()
    if($token -notmatch '^[0-9a-f]{64}$'){throw 'Local model-control token is invalid; repair the ignored runtime token file.'}
    return $token
}
