# Own child process only, never a service or a user application.
param([ValidateSet('Build','EditQA')][string]$Mode='Build')
$ErrorActionPreference='Stop'
if($env:GITHUB_ACTIONS -ne 'true' -or $env:GITHUB_EVENT_NAME -ne 'workflow_dispatch' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or $env:RUNNER_OS -ne 'Windows' -or $env:ImageOS -ne 'win22' -or $env:GITHUB_REPOSITORY -ine 'Omnicode786/alam-cad-windows-build'){throw 'Approved disposable GitHub Windows host only'}
$e=Get-Content -LiteralPath $env:GITHUB_EVENT_PATH -Raw|ConvertFrom-Json
if($e.repository.private -isnot [bool] -or $e.repository.private -or ($e.repository.PSObject.Properties['visibility'] -and $e.repository.visibility -ne 'public') -or $e.repository.default_branch -ne 'main' -or $e.repository.owner.login -ine 'Omnicode786' -or $e.repository.full_name -ine 'Omnicode786/alam-cad-windows-build' -or $env:GITHUB_REF -ne 'refs/heads/main' -or $env:GITHUB_ACTOR -ine 'Omnicode786' -or $env:GITHUB_TRIGGERING_ACTOR -ine 'Omnicode786' -or $e.inputs.reviewed -notin @($true,'true') -or $env:ALAM_INCLUDED_ONLY -ne 'true' -or $env:ALAM_DEPENDENCIES -ne 'cache-only'){throw 'Only public repository owner, exact default branch, positively confirmed manual run and cache-only dependency restore allowed'}
$pin=Get-Content -LiteralPath (Join-Path $PSScriptRoot 'source-lock.json') -Raw | ConvertFrom-Json
foreach($h in @($pin.commit,$pin.tree)){if($h -cnotmatch '^[0-9a-f]{40}$' -or $h -eq ('0'*40)){throw 'Unsealed V2 source commit/tree: refuse before any build work'}}
$root=(Resolve-Path -LiteralPath $env:GITHUB_WORKSPACE).Path
if([IO.Path]::GetPathRoot($root) -ine 'D:\'){throw 'Fresh D: workspace required'}
$worker=Join-Path $PSScriptRoot 'Native.ps1'
$log=Join-Path $root ("worker-"+$Mode+".log");$err=$log+'.err'
if((Test-Path -LiteralPath $log) -or (Test-Path -LiteralPath $err)){throw 'Refusing to reuse existing logs'}
$proc=Start-Process -FilePath (Get-Command pwsh.exe).Source -WindowStyle Hidden -ArgumentList @('-NoProfile','-NonInteractive','-File',('"{0}"' -f $worker),'-Mode',$Mode) -RedirectStandardOutput $log -RedirectStandardError $err -PassThru
$timer=[Diagnostics.Stopwatch]::StartNew()
$last=-1
try{
 while(!$proc.WaitForExit(2000)){
  $d=[IO.DriveInfo]::new('D:\').AvailableFreeSpace
  $c=[IO.DriveInfo]::new('C:\').AvailableFreeSpace
  if($d -lt 6GB -or $c -lt 4GB){throw 'Disk reserve reached; stopping before volume exhaustion'}
  $limit=if($Mode -eq 'Build'){270}else{70}
  if($timer.Elapsed.TotalMinutes -gt $limit){throw 'Stopped at included-compute time gate'}
  $m=[int][math]::Floor($timer.Elapsed.TotalMinutes)
  if($m -gt $last){$last=$m;Write-Output ("$Mode minute "+$m+", D free GiB "+[math]::Round($d/1GB,1));Get-Content -LiteralPath $log -Tail 2}
 }
 $proc.Refresh()
 if($proc.ExitCode -ne 0){Get-Content -LiteralPath $log -Tail 130;Get-Content -LiteralPath $err -Tail 55;throw "Worker $Mode failed with exit $($proc.ExitCode)"}
 Get-Content -LiteralPath $log -Tail 8
}finally{if(!$proc.HasExited){& "$env:SystemRoot\System32\taskkill.exe" /F /PID $proc.Id /T|Out-Null};$proc.Dispose()}
