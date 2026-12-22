# Wrapper for the disposable Windows CI process only; don't monitor/stop user applications.
$ErrorActionPreference='Stop'
if($env:GITLAB_CI -ne 'true' -or $env:CI_PROJECT_VISIBILITY -ne 'private' -or $env:CI_PIPELINE_SOURCE -ne 'web'){throw 'Private manual GitLab CI only'}
if($env:ALAM_INCLUDED_ONLY -ne 'verified' -or $env:ALAM_SOURCE_APPROVED -ne 'yes' -or [int]$env:ALAM_FREE_MINUTES -lt 200){throw 'Private source and included budget not verified'}
$root=(Resolve-Path -LiteralPath $env:CI_PROJECT_DIR).Path
$probe=Join-Path $root 'probe.json'
$atStart=(Get-Item -LiteralPath $root).PSDrive.Free
if($atStart -lt 60GB){
  if(!(Test-Path -LiteralPath $probe) -or $env:ALAM_VERIFIED_PROBE_SHA256 -notmatch '^[0-9a-fA-F]{64}$'){throw 'An owner-verified recent exact cache probe is required on this smaller host'}
  if((Get-FileHash -LiteralPath $probe).Hash -ne $env:ALAM_VERIFIED_PROBE_SHA256){throw 'Wrong probe artifact'}
  $p=Get-Content -LiteralPath $probe -Raw|ConvertFrom-Json
  if($p.schema -ne 1 -or $p.kind -ne 'public-kicad-cached-restore-only' -or $p.complete -ne $true -or $p.host -ne 'saas-windows-medium-amd64' -or $p.upstream -ne '1f667ac525d6b29f66e28f75daefec7ee619c571' -or $p.vcpkg -ne '0e5eb43501dab17aa055dd54bd7a8c018f330fe2'){throw 'Incompatible probe'}
  $age=([DateTime]::UtcNow-([datetime]::Parse($p.measured_utc).ToUniversalTime())).TotalHours
  if($age -lt -0.1 -or $age -gt 24 -or [int64]$p.installed_logical_bytes -le 0 -or [int64]$p.peak_observed_growth_bytes -le 0){throw 'Stale or invalid measured sizes'}
  $vswhere=Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
  $vs=& $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationVersion
  if(!$vs -or $vs -ne $p.msvc){throw 'Runner image MSVC changed; re-evaluate cache availability'}
  # Measured restore high-water plus conservative allowance for shallow source, tools,
  # Release intermediates, stage+ZIP, runtime and 3D-independent default libraries. Not a fit guarantee.
  $need=([int64]$p.peak_observed_growth_bytes*1.25)+31GB
  if($atStart -lt $need){throw "Measured plan does not fit. Free=$atStart, budget=$need bytes"}
} 
$env:ALAM_BOUNDED_WORKER="child:$PID"
$script=Join-Path $PSScriptRoot 'Build.ps1'
$stdout=Join-Path $root 'native-build.log';$stderr=Join-Path $root 'native-build.err'
$worker=Start-Process powershell.exe -WindowStyle Hidden -ArgumentList @('-NoProfile','-NonInteractive','-File',('"{0}"' -f $script),'-Mode','Build') -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru
$timer=[Diagnostics.Stopwatch]::StartNew();$last=-1
try{
 while(!$worker.WaitForExit(2000)){
   $free=(Get-Item -LiteralPath $root).PSDrive.Free
   if($free -lt 6GB -or $timer.Elapsed.TotalMinutes -gt 145){throw 'Stop before disk reserve or time budget exhausted; no package verified'}
   $m=[int][math]::Floor($timer.Elapsed.TotalMinutes)
   if($m -gt $last){$last=$m;Write-Output "Native build $m min; $([math]::Round($free/1GB,1)) GiB free";Get-Content -LiteralPath $stdout -Tail 1}
 }
 $worker.Refresh()
 if($worker.ExitCode -ne 0){Get-Content -LiteralPath $stderr -Tail 20;Get-Content -LiteralPath $stdout -Tail 20;throw "Native worker failed: $($worker.ExitCode)"}
 if(!(Test-Path -LiteralPath "$root/delivery/SHA256.txt")){throw 'Worker did not produce a verified archive checksum'}
}finally{if(!$worker.HasExited){& "$env:SystemRoot\System32\taskkill.exe" /F /PID $worker.Id /T|Out-Null};$worker.Dispose()}

