# Candidate private GitLab runner only. Public dependency inputs; no ALAM CAD source required.
param([string]$ReportFile='probe.json')
$ErrorActionPreference='Stop'
if($env:GITLAB_CI -ne 'true' -or $env:CI_PROJECT_VISIBILITY -ne 'private' -or $env:CI_PIPELINE_SOURCE -ne 'web'){throw 'Private manual GitLab CI only'}
if($env:ALAM_INCLUDED_ONLY -ne 'verified' -or [int]$env:ALAM_FREE_MINUTES -lt 230){throw 'Verify at least 230 remaining included minutes and no overages'}
$repo=(Resolve-Path -LiteralPath $env:CI_PROJECT_DIR).Path
if($ReportFile -ne 'probe.json'){throw 'Unexpected report path'}
$up='1f667ac525d6b29f66e28f75daefec7ee619c571'; $rev='0e5eb43501dab17aa055dd54bd7a8c018f330fe2'
$initial=(Get-Item -LiteralPath $repo).PSDrive.Free
# Measurement threshold, NOT a minimum for compilation. No native compile fallback.
if($initial -lt 20GB){throw 'Less than 20 GiB free: skip probe to conserve included quota'}
$root=Join-Path $repo '.probe'
if(Test-Path -LiteralPath $root){throw 'Fresh checkout expected'}
$ports=Join-Path $root 'p';$v=Join-Path $root 'v';$installed=Join-Path $root 'i'
New-Item -ItemType Directory "$ports/tools/custom_vcpkg_triplets" -Force | Out-Null
$inputs=@{'vcpkg.json'='e2495754f6eb73d891a3ca6eb3767d8605b633727b794ffbc9934be895f46c94';'vcpkg-configuration.json'='65ea26279388f668c30a9978d7e3426b0d09ef839ab8491684a5a9505c678b81';'tools/custom_vcpkg_triplets/x64-windows.cmake'='f1197cdd4ae8651fee6f99c6dee808d6afd535d125bd234818441c320fc1edc2'}
foreach($f in $inputs.Keys){
  $out=Join-Path $ports $f
  $url="https://gitlab.com/api/v4/projects/15502567/repository/files/$([uri]::EscapeDataString($f))/raw?ref=$up"
  Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $out
  if((Get-FileHash -LiteralPath $out).Hash -ne $inputs[$f]){throw "Invalid upstream $f"}
}
# The official Windows package recorded the CRLF checkout of this two-line triplet.
# Verify BOTH byte forms, then let vcpkg compute/check every actual ABI itself.
$tfile=Join-Path $ports 'tools/custom_vcpkg_triplets/x64-windows.cmake'
if((Get-FileHash -LiteralPath $tfile).Hash -ne 'f1197cdd4ae8651fee6f99c6dee808d6afd535d125bd234818441c320fc1edc2'){throw 'Unrecognized upstream triplet'}
$windowsText=[IO.File]::ReadAllText($tfile).Replace("`r`n","`n").Replace("`n","`r`n")
[IO.File]::WriteAllText($tfile,$windowsText,[Text.UTF8Encoding]::new($false))
if((Get-FileHash -LiteralPath $tfile).Hash -ne 'ea8165831374f113461b291848a8ac0301d89f80cb0b7c5f54789e89b476b6c6'){throw 'Triplet does not match official Windows checkout'}
function Run([string]$p,[string[]]$a){& $p @a;if($LASTEXITCODE){throw "$p exited $LASTEXITCODE"}}
Run git @('init','--quiet',$v)
Run git @('-C',$v,'fetch','--quiet','--depth=1','--no-tags','https://github.com/microsoft/vcpkg.git',$rev)
Run git @('-C',$v,'checkout','--quiet','--detach','FETCH_HEAD')
if((git -C $v rev-parse HEAD).Trim() -ne $rev){throw 'Wrong vcpkg source'}
$vswhere=Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
$vs=& $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if(!$vs){throw 'No MSVC x64'}
$msvc=& $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationVersion
$launch=Join-Path $vs 'Common7\Tools\Launch-VsDevShell.ps1'
& $launch -SkipAutomaticLocation -Arch amd64 -HostArch amd64
$env:VCPKG_DISABLE_METRICS='1';$env:VCPKG_MAX_CONCURRENCY='2';$env:VCPKG_PLATFORM_TOOLSET='v142'
$env:VCPKG_BINARY_SOURCES='clear;nuget,https://gitlab.com/api/v4/projects/27426693/packages/nuget/index.json,read'
$env:VCPKG_ROOT=$v
Run "$v/bootstrap-vcpkg.bat" @('-disableMetrics')
$all=@('install',"--x-manifest-root=$ports","--x-install-root=$installed",'--triplet=x64-windows','--host-triplet=x64-windows',"--overlay-triplets=$ports/tools/custom_vcpkg_triplets",'--only-binarycaching','--x-abi-tools-use-exact-versions')
if(($all -join '') -match ' '){throw 'Short workspace path without spaces required for vcpkg probe'}
$sw=[Diagnostics.Stopwatch]::StartNew()
$min=[math]::Min($initial,(Get-Item -LiteralPath $repo).PSDrive.Free)
$exe=Join-Path $v 'vcpkg.exe'
$p=Start-Process -FilePath $exe -ArgumentList $all -WindowStyle Hidden -RedirectStandardOutput "$root/restore.log" -RedirectStandardError "$root/restore.err" -PassThru
try{
 while(!$p.WaitForExit(2000)){
   $free=(Get-Item -LiteralPath $repo).PSDrive.Free; $min=[math]::Min($min,$free)
   if($free -lt 7GB -or $sw.Elapsed.TotalMinutes -gt 20){throw 'Aborting bounded probe before disk or time budget is exhausted'}
 }
 $p.Refresh()
 if($p.ExitCode -ne 0){Get-Content -LiteralPath "$root/restore.err" -Tail 12;Get-Content -LiteralPath "$root/restore.log" -Tail 12;throw 'No exact binary restore; do not run the build or assume public index means matching cache'}
} finally {if(!$p.HasExited){ & "$env:SystemRoot\System32\taskkill.exe" /F /PID $p.Id /T | Out-Null};$p.Dispose()}
$final=(Get-Item -LiteralPath $repo).PSDrive.Free
$min=[math]::Min($min,$final)
$bytes=(Get-ChildItem -LiteralPath $installed -File -Recurse -Force | Measure-Object -Property Length -Sum).Sum
if($bytes -le 0 -or !(Test-Path -LiteralPath "$installed/x64-windows/include")){throw 'No installed binary dependencies to measure'}
$tripletStatus=Get-Content -LiteralPath "$installed/vcpkg/status" -Raw
foreach($port in @('wxwidgets-34','opencascade','ngspice','protobuf')){if($tripletStatus -notmatch "(?m)^Package: $([regex]::Escape($port))\r?$"){throw "Missing expected port $port"}}
$r=[ordered]@{schema=1;kind='public-kicad-cached-restore-only';complete=$true;upstream=$up;vcpkg=$rev;host='saas-windows-medium-amd64';msvc=$msvc;job=$env:CI_JOB_ID;measured_utc=[DateTime]::UtcNow.ToString('o');initial_free_bytes=$initial;minimum_observed_free_bytes=$min;final_free_bytes=$final;peak_observed_growth_bytes=($initial-$min);installed_logical_bytes=$bytes;restore_elapsed_seconds=[int]$sw.Elapsed.TotalSeconds}
$r|ConvertTo-Json|Set-Content -LiteralPath "$repo/probe.json" -Encoding UTF8
$r|ConvertTo-Json

