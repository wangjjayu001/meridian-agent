$ErrorActionPreference='Stop'
$dir=Join-Path $env:LOCALAPPDATA 'MeridianLocal/inference'
$python=Join-Path $env:USERPROFILE '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'
if(!(Test-Path $python)){$python=(Get-Command python).Source}
$endpoint='http://127.0.0.1:19573/health'
$ready=$false
try{$ready=(Invoke-RestMethod -Uri $endpoint -TimeoutSec 2).service -eq 'meridian-local-cli'}catch{}
if(!$ready){
 New-Item -Path $dir -ItemType Directory -Force | Out-Null
 $proc=Start-Process -FilePath $python -ArgumentList @('-X','utf8',('"{0}"' -f "$PSScriptRoot/codex_provider.py")) -WorkingDirectory $dir -WindowStyle Hidden -RedirectStandardError "$dir/error.log" -PassThru
 for($i=0;$i -lt 10;$i++){
  Start-Sleep -Milliseconds 400
  if($proc.HasExited){throw "模型服务退出，请查看 $dir/error.log"}
  try{$ready=(Invoke-RestMethod -Uri $endpoint -TimeoutSec 2).service -eq 'meridian-local-cli'}catch{}
  if($ready){break}
 }
}
if(!$ready){throw 'Codex inference bridge unavailable'}
Invoke-RestMethod -Uri $endpoint
