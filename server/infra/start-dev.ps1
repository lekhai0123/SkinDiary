$ErrorActionPreference='Stop'
$serverRoot=Split-Path $PSScriptRoot -Parent
$runtime=Join-Path $PSScriptRoot 'runtime'
$pgBin=Join-Path $runtime 'postgres/pgsql/bin'
$pgData=Join-Path $PSScriptRoot 'postgres-data'
$envFile=Join-Path $serverRoot '.env'
if(!(Test-Path (Join-Path $pgBin 'initdb.exe'))) {throw 'Extract the official PostgreSQL Windows binaries into infra/runtime/postgres first.'}
if(!(Test-Path (Join-Path $runtime 'qdrant/qdrant.exe'))) {throw 'Extract the official Qdrant Windows binary into infra/runtime/qdrant first.'}
if(!(Test-Path $envFile)) {
    function New-DevSecret {
        $bytes=New-Object byte[] 32
        $generator=[System.Security.Cryptography.RandomNumberGenerator]::Create()
        try {$generator.GetBytes($bytes);[BitConverter]::ToString($bytes).Replace('-','').ToLower()} finally {$generator.Dispose()}
    }
    $pgSecret=New-DevSecret
    $qdrantSecret=New-DevSecret
    # Secrets stay in ignored .env; never print them or put them in process arguments.
    @("DATABASE_URL=postgresql://diarydev:$pgSecret@127.0.0.1:54329/skindiary","QDRANT_URL=http://127.0.0.1:6333","QDRANT_API_KEY=$qdrantSecret","EMBEDDING_MODEL=BAAI/bge-m3","EMBEDDING_DIM=1024","EMBEDDING_URL=http://127.0.0.1:8766/v1","QDRANT_COLLECTION=skindiary_kb_bge_m3") | Set-Content -LiteralPath $envFile -Encoding ascii
} else {
    $config=@{}
    Get-Content -LiteralPath $envFile | ForEach-Object {if($_ -match '^([^#=]+)=(.*)$') {$config[$Matches[1]]=$Matches[2]}}
    $pgSecret=([uri]$config['DATABASE_URL']).UserInfo.Split(':')[1]
    $qdrantSecret=$config['QDRANT_API_KEY']
}
if(!(Test-Path (Join-Path $pgData 'PG_VERSION'))) {
    $passwordFile=Join-Path $runtime 'pg-password.tmp'
    try {
        $pgSecret | Set-Content -LiteralPath $passwordFile -Encoding ascii
        & (Join-Path $pgBin 'initdb.exe') -D $pgData -U diarydev --auth-host=scram-sha-256 --auth-local=scram-sha-256 --encoding=UTF8 --locale=C --pwfile=$passwordFile
        if($LASTEXITCODE) {throw 'initdb failed'}
    } finally {Remove-Item -LiteralPath $passwordFile -ErrorAction SilentlyContinue}
}
& (Join-Path $pgBin 'pg_ctl.exe') -D $pgData status *> $null
if($LASTEXITCODE -ne 0) {
    $started=Start-Process -FilePath (Join-Path $pgBin 'pg_ctl.exe') -ArgumentList @('-D',$pgData,'-l',(Join-Path $runtime 'postgres.log'),'-o','"-h 127.0.0.1 -p 54329"','-w','start') -WindowStyle Hidden -PassThru
    if(!$started.WaitForExit(15000)) {throw 'PostgreSQL startup timed out'}
    if($started.ExitCode) {throw 'PostgreSQL startup failed; inspect infra/runtime/postgres.log'}
}
$env:PGPASSWORD=$pgSecret
try {
    $exists=& (Join-Path $pgBin 'psql.exe') -h 127.0.0.1 -p 54329 -U diarydev -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='skindiary'"
    if($exists -ne '1') {& (Join-Path $pgBin 'createdb.exe') -h 127.0.0.1 -p 54329 -U diarydev skindiary; if($LASTEXITCODE) {throw 'createdb failed'}}
} finally {Remove-Item Env:PGPASSWORD}
$qdrantConfig=Join-Path $runtime 'qdrant-config.yaml'
@("telemetry_disabled: true","storage:","  storage_path: ./infra/qdrant-storage","service:","  host: 127.0.0.1","  http_port: 6333","  grpc_port: 6334","  api_key: $qdrantSecret") | Set-Content -LiteralPath $qdrantConfig -Encoding ascii
function Test-QdrantService {
    try {
        $state=Invoke-RestMethod -Uri 'http://127.0.0.1:6333/collections' -Headers @{ 'api-key'=$qdrantSecret } -TimeoutSec 2
        return $null -ne $state.result
    } catch { return $false }
}
$qdrantListener=Get-NetTCPConnection -LocalPort 6333 -State Listen -ErrorAction SilentlyContinue
if($qdrantListener) {
    if(!(Test-QdrantService)) { throw 'Port 6333 is occupied by an unverified Qdrant service or invalid API key. Check the listener and configuration before retrying.' }
} else {
    $qdrantProcess=Start-Process -FilePath (Join-Path $runtime 'qdrant/qdrant.exe') -ArgumentList @('--config-path',$qdrantConfig) -WorkingDirectory $serverRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runtime 'qdrant.log') -RedirectStandardError (Join-Path $runtime 'qdrant-error.log') -PassThru
    $qdrantReady=$false
    for($attempt=0;$attempt -lt 60;$attempt++) {
        Start-Sleep -Seconds 1
        if(Test-QdrantService) { $qdrantReady=$true; break }
        if($qdrantProcess.HasExited) { throw 'Qdrant exited during startup; inspect infra/runtime/qdrant-error.log' }
    }
    if(!$qdrantReady) { throw 'Qdrant did not become ready within 60 seconds; inspect infra/runtime/qdrant-error.log' }
    $qdrantProcess.Id | Set-Content -LiteralPath (Join-Path $runtime 'qdrant.pid')
}
Write-Output 'PostgreSQL: 127.0.0.1:54329; Qdrant: 127.0.0.1:6333. Credentials are in ignored .env.'
