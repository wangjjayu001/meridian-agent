param([ValidateSet('start','status','stop')][string]$Action='start')
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$meridianRuntime=Join-Path $PSScriptRoot 'deploy\public-demo\runtime'
$meridianProcessFile=Join-Path $meridianRuntime 'process.json'
$meridianTunnelLog=Join-Path $meridianRuntime 'pinggy.log'
$meridianGateway=@('compose','-f','deploy/public-demo/compose.yml')
$meridianApp=@('compose','--env-file','deploy/.env','-f','deploy/compose.yml','-f','deploy/compose.local.yml')

function Invoke-DemoDocker([string[]]$Arguments) {
    & docker @Arguments
    if ($LASTEXITCODE -ne 0) { throw 'Docker command failed; the local application data was not removed.' }
}
function Get-DemoProcess([string]$RecordFile=$meridianProcessFile) {
    if (-not (Test-Path -LiteralPath $RecordFile)) { return $null }
    $saved=Get-Content -LiteralPath $RecordFile -Raw | ConvertFrom-Json
    $candidate=Get-Process -Id $saved.pid -ErrorAction SilentlyContinue
    if (-not $candidate -or $candidate.ProcessName -ne 'ssh') { return $null }
    $details=Get-CimInstance Win32_Process -Filter ('ProcessId='+$candidate.Id)
    if ($saved.provider -eq 'pinggy') {
        if ($details.CommandLine -notmatch '0:127\.0\.0\.1:5574' -or $details.CommandLine -notmatch 'meridian@free\.pinggy\.io') { return $null }
    } elseif ($saved.provider -eq 'localhost.run') {
        if ($details.CommandLine -notmatch '80:127\.0\.0\.1:5574' -or $details.CommandLine -notmatch 'nokey@localhost\.run') { return $null }
    } else { return $null }
    return $candidate
}
function Get-DemoAddress {
    if (-not (Test-Path -LiteralPath $meridianTunnelLog)) { return $null }
    $log=Get-Content -LiteralPath $meridianTunnelLog -Raw
    if ([string]::IsNullOrWhiteSpace($log)) { return $null }
    $match=[regex]::Match($log,'https://[a-z0-9.-]+\.run\.pinggy-free\.link')
    if (-not $match.Success) { return $null }
    $saved=Get-Content -LiteralPath $meridianProcessFile -Raw | ConvertFrom-Json
    $started=[DateTimeOffset]::Parse($saved.startedAt)
    $url=$match.Value
    @{url=$url;provider='pinggy';createdAt=$started.ToString('o');maximumSessionMinutes=60;expiresAt=$started.AddMinutes(60).ToString('o')} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $meridianRuntime 'address.json') -Encoding utf8
    return $url
}

if ($Action -eq 'status') {
    $meridianProcess=Get-DemoProcess
    if ($meridianProcess) {
        $saved=Get-Content -LiteralPath $meridianProcessFile -Raw | ConvertFrom-Json
        if ($saved.provider -eq 'pinggy') {
            Write-Output ('Public demo: '+(Get-DemoAddress))
            $expires=[DateTimeOffset]::Parse($saved.startedAt).AddMinutes(60)
            Write-Output ('Free session expires by: '+$expires.ToOffset([TimeSpan]::FromHours(8)).ToString('yyyy-MM-dd HH:mm:ss zzz'))
        } else { Write-Output 'Legacy localhost.run tunnel is running; execute start to switch to the faster tested route.' }
    } else { Write-Output 'Public tunnel is stopped. Run ./start-public-demo.ps1 start to obtain a new address.' }
    Invoke-DemoDocker ($meridianGateway+@('ps'))
    exit 0
}
if ($Action -eq 'stop') {
    foreach ($record in @($meridianProcessFile,(Join-Path $meridianRuntime 'legacy-process.json'))) {
        $meridianProcess=Get-DemoProcess $record
        if ($meridianProcess) { Stop-Process -Id $meridianProcess.Id }
    }
    Invoke-DemoDocker ($meridianGateway+@('stop'))
    Invoke-DemoDocker ($meridianApp+@('up','-d','--no-deps','--no-build','--wait','--wait-timeout','90','backend'))
    Write-Output 'Public demo stopped; the local CloudAI application remains available on port 5573.'
    exit 0
}

New-Item -ItemType Directory -Path $meridianRuntime -Force | Out-Null
Invoke-DemoDocker ($meridianGateway+@('up','-d','--wait','--wait-timeout','45'))
$meridianProcess=Get-DemoProcess
if ($meridianProcess) {
    $saved=Get-Content -LiteralPath $meridianProcessFile -Raw | ConvertFrom-Json
    if ($saved.provider -eq 'localhost.run') {
        Copy-Item -LiteralPath $meridianProcessFile -Destination (Join-Path $meridianRuntime 'legacy-process.json')
        $meridianProcess=$null
    }
}
if (-not $meridianProcess) {
    # Reuse the already verified trial when migrating from localhost.run.
    $meridianTrialFile=Join-Path $meridianRuntime 'pinggy-process.json'
    $meridianTrial=Get-DemoProcess $meridianTrialFile
    if ($meridianTrial) {
        Copy-Item -LiteralPath $meridianTrialFile -Destination $meridianProcessFile
        $meridianProcess=$meridianTrial
    }
}
if (-not $meridianProcess) {
    $meridianSsh=Join-Path $env:WINDIR 'System32\OpenSSH\ssh.exe'
    $meridianKey=Join-Path $meridianRuntime 'pinggy_ed25519'
    if (-not (Test-Path -LiteralPath $meridianKey)) {
        # Node preserves the empty passphrase argument on Windows PowerShell.
        $meridianKeygen="const cp=require('node:child_process');cp.execFileSync(process.env.WINDIR+'/System32/OpenSSH/ssh-keygen.exe',['-q','-t','ed25519','-N','','-f',process.argv[1]]);"
        & node -e $meridianKeygen $meridianKey
        if ($LASTEXITCODE -ne 0) { throw 'Could not create the dedicated tunnel identity.' }
    }
    $meridianSshArgs=@('-T','-p','443','-i',('"'+$meridianKey+'"'),'-o','BatchMode=yes','-o','StrictHostKeyChecking=accept-new','-o',('UserKnownHostsFile="'+$meridianRuntime+'\known_hosts"'),'-o','IdentitiesOnly=yes','-o','IdentityAgent=none','-o','ConnectTimeout=15','-o','ServerAliveInterval=30','-o','ServerAliveCountMax=3','-o','ExitOnForwardFailure=yes','-R','0:127.0.0.1:5574','meridian@free.pinggy.io')
    $meridianProcess=Start-Process -FilePath $meridianSsh -ArgumentList $meridianSshArgs -WindowStyle Hidden -PassThru -RedirectStandardOutput $meridianTunnelLog -RedirectStandardError (Join-Path $meridianRuntime 'pinggy-error.log')
    @{pid=$meridianProcess.Id;provider='pinggy';startedAt=[DateTimeOffset]::Now.ToString('o')} | ConvertTo-Json | Set-Content -LiteralPath $meridianProcessFile -Encoding utf8
}
$meridianDeadline=[DateTimeOffset]::Now.AddSeconds(35)
$meridianUrl=$null
do {
    $meridianUrl=Get-DemoAddress
    if ($meridianUrl) { break }
    if (-not (Get-DemoProcess)) { throw 'The tunnel stopped before registering an address. Check deploy/public-demo/runtime/pinggy-error.log.' }
    Start-Sleep -Milliseconds 500
} while ([DateTimeOffset]::Now -lt $meridianDeadline)
if (-not $meridianUrl) { throw 'No tunnel address was returned in time.' }
('MERIDIAN_DEMO_URL='+$meridianUrl) | Set-Content -LiteralPath 'deploy/.public-demo.env' -Encoding ascii
Invoke-DemoDocker @('compose','--env-file','deploy/.env','--env-file','deploy/.public-demo.env','-f','deploy/compose.yml','-f','deploy/compose.local.yml','-f','deploy/public-demo/public-url.override.yml','up','-d','--no-deps','--no-build','--wait','--wait-timeout','90','backend')
$legacy=Get-DemoProcess (Join-Path $meridianRuntime 'legacy-process.json')
if ($legacy) { Stop-Process -Id $legacy.Id }
Write-Output ('Public HTTPS demo: '+$meridianUrl)
$saved=Get-Content -LiteralPath $meridianProcessFile -Raw | ConvertFrom-Json
$expires=[DateTimeOffset]::Parse($saved.startedAt).AddMinutes(60)
Write-Output ('Free session expires by: '+$expires.ToOffset([TimeSpan]::FromHours(8)).ToString('yyyy-MM-dd HH:mm:ss zzz'))
Write-Output 'The first browser visit may show a Pinggy notice; choose Enter site. Use the existing platform account.'
Write-Output 'This computer, Docker Desktop and the SSH tunnel must stay running. Restart after expiry to obtain a new address.'
