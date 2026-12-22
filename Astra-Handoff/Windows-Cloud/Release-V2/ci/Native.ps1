# SPDX-License-Identifier: GPL-3.0-or-later
# Owner-authorized, public, standard hosted release build. No source edits, code signing or autopublishing.
param([ValidateSet('Build','Smoke','EditQA')][string]$Mode='Build')
$ErrorActionPreference='Stop'
$sourceUrl='https://github.com/Omnicode786/alam-cad-windows-build.git'
$owner='Omnicode786'
if($env:GITHUB_ACTIONS -ne 'true' -or $env:GITHUB_EVENT_NAME -cne 'workflow_dispatch' -or $env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or $env:RUNNER_OS -cne 'Windows' -or $env:RUNNER_ARCH -cne 'X64' -or $env:ImageOS -cne 'win22' -or $env:GITHUB_REPOSITORY -ine 'Omnicode786/alam-cad-windows-build' -or $env:GITHUB_REPOSITORY_OWNER -ine $owner -or $env:GITHUB_ACTOR -ine $owner -or $env:GITHUB_TRIGGERING_ACTOR -ine $owner){throw 'Only the repository owner on an ordinary GitHub-hosted Windows 2022 x64 manual run'}
$event=Get-Content -LiteralPath $env:GITHUB_EVENT_PATH -Raw|ConvertFrom-Json
if($event.repository.private -isnot [bool] -or $event.repository.private -or $event.repository.full_name -ine 'Omnicode786/alam-cad-windows-build' -or $event.repository.owner.login -ine $owner -or $event.repository.default_branch -cne 'main' -or $env:GITHUB_REF -cne 'refs/heads/main' -or [string]$event.inputs.reviewed -ine 'true' -or $env:ALAM_INCLUDED_ONLY -cne 'true' -or $env:ALAM_DEPENDENCIES -cne 'cache-only'){throw 'Only the explicitly reviewed, public main-branch, cache-only standard runner is allowed'}
$here=$PSScriptRoot
$lockPath=Join-Path $here 'source-lock.json'
$pin=Get-Content -LiteralPath $lockPath -Raw|ConvertFrom-Json
if($pin.schema -ne 1 -or $pin.repo -cne $sourceUrl -or $pin.branch -cne 'alam-cad-v2'){throw 'Incorrect source lock identity'}
foreach($v0 in @($pin.commit,$pin.tree)){if($v0 -isnot [string] -or $v0 -cnotmatch '^[0-9a-f]{40}$' -or $v0 -ceq ('0'*40)){throw 'Missing, invalid or unsealed exact V2 source commit/tree'}}
$sourceCommit=$pin.commit;$sourceTree=$pin.tree
$env:GIT_TERMINAL_PROMPT='0'
$root=(Resolve-Path -LiteralPath $env:GITHUB_WORKSPACE).Path
if([IO.Path]::GetPathRoot($root) -ine 'D:\'){throw 'Expected fresh workspace on D:, not user/system disk'}
$up='1f667ac525d6b29f66e28f75daefec7ee619c571'
$builderVersion='f8a086c150f104b1332c3c4b766fe18863371ddf'
$vcpkgVersion='0e5eb43501dab17aa055dd54bd7a8c018f330fe2'
function Run([string]$Program,[string[]]$Arguments){ & $Program @Arguments; if ($LASTEXITCODE -ne 0){throw "$Program failed with $LASTEXITCODE"} }
function Space([int]$n){$v=(Get-Item -LiteralPath $root).PSDrive.Free; if($v -lt [int64]$n*1GB){throw "Requires $n GiB free on workspace; found $([math]::Round($v/1GB,1))."}}
function Checkout([string]$url,[string]$rev,[string]$dir){
 $isSource=$url -ceq $sourceUrl
 Run git @('init','--quiet',$dir)
 Run git @('-C',$dir,'config','--local','core.symlinks','false')
 Run git @('-C',$dir,'-c','credential.helper=','-c','gc.auto=0','fetch','--quiet','--no-tags','--depth=1',$url,$rev)
 $fetched=(& git -C $dir rev-parse --verify 'FETCH_HEAD^{commit}')
 if($LASTEXITCODE -ne 0 -or $fetched -cne $rev){throw 'Fetched commit differs from exact pin'}
 if($isSource){
   $tree=(& git -C $dir rev-parse --verify 'FETCH_HEAD^{tree}')
   if($LASTEXITCODE -ne 0 -or $tree -cne $sourceTree -or $rev -cne $sourceCommit){throw 'Fetched public source tree/commit differs from source-lock.json'}
   $members=@(& git -C $dir ls-tree -r FETCH_HEAD)
   if($LASTEXITCODE -ne 0 -or !$members.Count){throw 'Cannot inspect source tree before checkout'}
   # Upstream used an absolute Linux CI link; the fork may use a relative link or a materialized
   # plain pointer. Do not follow any of them. Source snapshots must have no other gitlinks/symlinks.
   $special=@($members|Where-Object {$_ -match '^(120000|160000) '})
   if($special.Count -gt 1 -or $special.Count -eq 1 -and $special[0] -cnotmatch '^120000 blob (?:c4ee07d69e1d221a78751c577978fbeb01d13004|35a4f7acc6fcd705dc23848e24b447a9aad370d0)\tqa/tests/resources$'){throw 'Unexpected special member in pinned source'}
   $q=@($members|Where-Object {$_ -match '\tqa/tests/resources$'})
   if($q.Count -ne 1 -or $q[0] -cnotmatch '^(?:100644|120000) blob (?:35a4f7acc6fcd705dc23848e24b447a9aad370d0|c4ee07d69e1d221a78751c577978fbeb01d13004)\tqa/tests/resources$'){throw 'Unexpected QA resource pointer'}
 }
 $autocrlf=if($rev -eq $vcpkgVersion){'true'}else{'false'}
 Run git @('-C',$dir,'config','--local','core.autocrlf',$autocrlf)
 Run git @('-C',$dir,'-c','core.longpaths=true','checkout','--quiet','--detach','FETCH_HEAD')
 if((git -C $dir rev-parse HEAD).Trim() -cne $rev){throw 'Checked-out revision differs from pin'}
 if($isSource){
   $stub=Get-Item -LiteralPath "$dir/qa/tests/resources"
   if($stub.PSIsContainer -or ($stub.Attributes -band [IO.FileAttributes]::ReparsePoint) -or ([IO.File]::ReadAllText($stub.FullName) -cnotin @('../resources','/work/qa/resources')) -or !(Test-Path -LiteralPath "$dir/qa/resources/windows/fonts" -PathType Container)){throw 'Not the inert checked-out QA resource pointer and separate tracked resource directory'}
 }
}
function Assert-PinnedText([string]$Repo,[string]$Revision,[string]$Rel,[string]$Expected,[string]$WindowsCopy='-'){
 # git show must remain a byte stream, not a PowerShell text pipeline.
 # Accept only whole-file LF or whole-file CRLF; do not silently repair mixed EOLs, BOMs, or payload changes.
 @'
import hashlib, pathlib, subprocess, sys
repo, revision, rel, digest, output = sys.argv[1:]
blob = subprocess.check_output(["git","-C",repo,"cat-file","blob",revision+":"+rel])
def sha(data): return hashlib.sha256(data).hexdigest()
if sha(blob) != digest.lower() or b"\r" in blob or b"\n" not in blob:
    raise SystemExit("Unexpected pinned Git blob %s: %s" % (rel,sha(blob)))
windows = blob.replace(b"\n", b"\r\n")
disk = (pathlib.Path(repo) / rel).read_bytes()
if disk != blob and disk != windows:
    raise SystemExit("Unexpected checkout bytes %s: %s" % (rel,sha(disk)))
if output != "-":
    pathlib.Path(output).write_bytes(windows)
print("Verified pinned Git and checkout bytes:", rel, "LF" if disk == blob else "CRLF")
'@ | & python.exe -I - $Repo $Revision $Rel $Expected $WindowsCopy
 if($LASTEXITCODE -ne 0){throw "Pinned text verification failed: $Rel"}
}
function MustExist([string]$base,[string[]]$paths){foreach($p in $paths){if(!(Test-Path -LiteralPath (Join-Path $base $p))){throw "Missing package member: $p"}}}
$release=Join-Path $root 'delivery'
$archive=Join-Path $release 'ALAM-CAD-Windows-x64.zip'
$manifest=Join-Path $release 'SHA256.txt'
function Check-Tables([string]$base,[switch]$Rebase){
 $template=Join-Path $base 'share/kicad/template'
 foreach($row in @(@('sym-lib-table','SYMBOL_DIR','symbols','Device.kicad_sym'),@('fp-lib-table','FOOTPRINT_DIR','footprints','Resistor_SMD.pretty'))){
  $table=Join-Path $template $row[0]; $data=[IO.File]::ReadAllText($table)
  $old='${KICAD10_'+$row[1]+'}/'; $new='${KICAD11_'+$row[1]+'}/'
  if($Rebase){
    if(!$data.Contains($old)){throw "Unexpected stock table format $table"}
    $data=$data.Replace($old,$new);[IO.File]::WriteAllText($table,$data,[Text.UTF8Encoding]::new($false))
  }
  $hits=[regex]::Matches($data,'\(uri\s+"([^"]+)"\)')
  if($hits.Count -ne $(if($row[1] -eq 'SYMBOL_DIR'){223}else{155}) -or !$data.Contains($new+$row[3])){throw "Missing representative stock library in $table"}
  foreach($m in $hits){$uri=$m.Groups[1].Value
    if(!$uri.StartsWith($new)){throw "Unresolved stock library URI: $uri"}
    $leaf=$uri.Substring($new.Length)
    if(!$leaf -or $leaf -match '[/\\:]|\.\.' -or !(Test-Path -LiteralPath (Join-Path "$base/share/kicad/$($row[2])" $leaf))){throw "Stock library missing: $uri"}
  }
  Write-Host ("Validated "+$hits.Count+" installed URIs in "+$row[0])
 }
}
if ($Mode -eq 'Smoke') {
 if((Get-FileHash -LiteralPath $archive).Hash -ne (Get-Content -LiteralPath $manifest -Raw).Trim()){throw 'Archive checksum mismatch'}
 $test=Join-Path $root 'unpacked'
 if(Test-Path -LiteralPath $test){throw 'Fresh smoke directory required'}
 Run 7z @('x',$archive,"-o$test",'-y')
 MustExist $test @('bin/kicad.exe','bin/kicad-cli.exe','bin/eeschema.exe','bin/pcbnew.exe','bin/gerbview.exe','bin/_eeschema.dll','bin/_pcbnew.dll','share/kicad/symbols','share/kicad/footprints','share/kicad/template','mcp-python/python.exe','alam-cad/mcp_stdio/server.py','BUILD-IDENTITY.json','CAPABILITY-REGISTER.json','alam-cad/project_memory/journal.py','alam-cad/editing/silk_move.h','COPYRIGHT.txt','lib/ngspice','share/kicad/internat')
 if (!(Get-ChildItem "$test/share/kicad/symbols" -Recurse -File | Select-Object -First 1) -or !(Get-ChildItem "$test/share/kicad/footprints" -Filter '*.kicad_mod' -File -Recurse | Select-Object -First 1)){throw 'Empty libraries'}
 $gold=Join-Path $test 'qa/data/cli/basic_test/basic_test.erc.json'
 if(!(Test-Path -LiteralPath $gold -PathType Leaf) -or (Get-FileHash -LiteralPath $gold).Hash -ine '645a30ea0acce4820f30f0b0398e4d0ea6dd1eae3906a47965cf6a6a5b7bb23d'){throw 'Missing or changed packaged ERC reference'}
 $id=Get-Content "$test/BUILD-IDENTITY.json" -Raw | ConvertFrom-Json
 if($id.source_commit -cne $sourceCommit -or $id.source_tree -cne $sourceTree -or $id.source_repo -cne $sourceUrl -or $id.upstream -cne $up -or (Get-FileHash -LiteralPath "$test/SOURCE-LOCK.json").Hash -ne (Get-FileHash -LiteralPath $lockPath).Hash){throw 'Wrong V2 package source identity'}
 $env:KICAD_CONFIG_HOME=Join-Path $root 'clean-settings'
 $env:PYTHONPATH=$null; $env:PYTHONHOME=$null
 $env:ALAM_NATIVE_KICAD_CLI=Join-Path $test 'bin/kicad-cli.exe'
 $env:PATH="$env:SystemRoot\system32;$env:SystemRoot"
 $v=(& $env:ALAM_NATIVE_KICAD_CLI version --format commit | Out-String).Trim()
 if($LASTEXITCODE -ne 0 -or $v -cne $sourceCommit){throw "Wrong CLI commit or loader failure: $v"}
 $py=Join-Path $test 'mcp-python/python.exe'
 Run $py @('-I','-B',"$test/model-packs/provision.py",'verify','--pack','reference','--pack','four-layer','--root',"$test/share/kicad/3dmodels")
 Run $py @('-I','-B',"$here/Product-V2.py",'--package',$test)
 Run $py @('-I','-B','-m','unittest','discover','-s',"$test/alam-cad/diagnostics",'-p','test_adapter.py')
 foreach($f in @('mcp_stdio/test_stdio.py','mcp_stdio/test_native_stdio.py','mcp_stdio/test_engineering.py','mcp_stdio/test_engineering_stdio.py','mcp_stdio/test_model_coverage.py','mcp_stdio/test_models_stdio.py','editing/test_fixture_v3_mcp.py','project_memory/test_journal.py','project_memory/test_memory_stdio.py')){Run $py @('-I','-B',"$test/alam-cad/$f")}
 # Real subprocess replay-safety tests in the isolated package; no external PYTHONPATH.
 Run $py @('-I','-B','-c','import sys,unittest; sys.path.insert(0,sys.argv.pop(1));unittest.main(module="agent_workflow.test_policy",verbosity=2)',"$test/alam-cad")
 # Regenerate and validate the four-layer benchmark in a fresh temporary QA project, not a user PCB.
 Run $py @('-I','-B','-c','import pathlib,runpy,sys; f=pathlib.Path(sys.argv.pop(1));sys.path.insert(0,str(f.parent));runpy.run_path(str(f),run_name="__main__")',"$test/alam-cad/benchmarks/alam-four-layer/check.py",'--cli',$env:ALAM_NATIVE_KICAD_CLI,'--share',"$test/share/kicad",'--models',"$test/share/kicad/3dmodels",'--full','--out',"$root/circuitdeck-validation")
 Check-Tables $test
 # This flag affects only child processes of this hosted smoke job, never the user's settings.
 $env:KICAD_SOFTWARE_RENDERING='1'
$helper=Join-Path $PSScriptRoot 'UiSummary.ps1'
$legacyPs=Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe'
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class AlamWin {
  [DllImport("user32.dll")] public static extern bool IsWindowEnabled(IntPtr h);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern IntPtr GetLastActivePopup(IntPtr h);
}
"@
function Dump-Dialog([int]$procId){
  # UI Automation providers can hang; bound them in a separate process. Never invoke its controls.
  $out=Join-Path $root "diagnostic-$procId.log"
  $h=Start-Process -FilePath $legacyPs -ArgumentList @('-NoLogo','-NoProfile','-NonInteractive','-File',('"{0}"' -f $helper),'-TargetProcessId',$procId) -WindowStyle Hidden -PassThru -RedirectStandardOutput $out
  try{if(!$h.WaitForExit(8000)){Write-Host 'Dialog diagnostics timed out';$h.Kill();$null=$h.WaitForExit(1000)}
    if(Test-Path -LiteralPath $out){Get-Content -LiteralPath $out -TotalCount 30|ForEach-Object {Write-Host ("UIA: "+$_)}}
  }finally{$h.Dispose()}
}
function Observe([string]$Exe,[string[]]$OpenFiles,[string]$Pattern,[string]$Which){
  $start=@{FilePath=(Join-Path $test "bin/$Exe");WorkingDirectory=$test;PassThru=$true}
  if($OpenFiles.Count){$start.ArgumentList=$OpenFiles}
  $p=Start-Process @start
  try{
    $stable=0
    for($i=0;$i -lt 85;$i++){
      Start-Sleep -Seconds 1;$p.Refresh()
      if($p.HasExited){throw ("$Which exited prematurely: "+$p.ExitCode)}
      $h=$p.MainWindowHandle
      if($h -ne 0 -and $p.MainWindowTitle -match $Pattern -and $p.Responding -and [AlamWin]::IsWindowVisible($h) -and [AlamWin]::IsWindowEnabled($h)){
        $pop=[AlamWin]::GetLastActivePopup($h)
        if($pop -eq $h -or $pop -eq [IntPtr]::Zero -or ![AlamWin]::IsWindowVisible($pop)){$stable++}else{$stable=0}
      }else{$stable=0}
      if($stable -ge 3){Write-Host ("$Which observed in foreground-capable, responsive window: "+$p.MainWindowTitle);return}
    }
    Dump-Dialog $p.Id;throw "$Which expected window not observed or blocked by modal; no GUI pass"
  }finally{if(!$p.HasExited){$p.Kill();$null=$p.WaitForExit(2000)};$p.Dispose()}
}
 # Pristine, separate profile. A visible setup dialog is evidence for setup, not the manager.
 $env:KICAD_CONFIG_HOME=Join-Path $root 'fresh-ui-settings'
 Observe 'kicad.exe' @() '^ALAM CAD Setup$' 'First-run wizard'
 # Fabricate only this CI account's test profile according to the native wizard providers.
 # Do not send update checks or telemetry; do not use any existing user configuration or project.
 $env:KICAD_CONFIG_HOME=Join-Path $root 'fixture-ui-settings';$cfg=Join-Path $env:KICAD_CONFIG_HOME '11.0'
 if(Test-Path -LiteralPath $env:KICAD_CONFIG_HOME){throw 'The disposable smoke seed must start empty'}
 New-Item -ItemType Directory -Path $cfg |Out-Null
 $commonSeed=@{do_not_show_again=@{data_collection_prompt=$true;update_check_prompt=$true}}
 # Mirror model_preview_manager_windows.cpp::FileVersion: the four FIXEDFILEINFO parts
 # of the adjacent preview DLL, not CLI/product/display version. Same preference as
 # "Skip This Version"; no shell registration and no effect on in-app 3D models.
 $handler=Join-Path $test 'bin/kicad_3d_model_previewer.dll'
 if(Test-Path -LiteralPath $handler -PathType Leaf){
   $vi=[Diagnostics.FileVersionInfo]::GetVersionInfo($handler)
   if($vi.FileVersion){
     $token='windows-preview-handler-v1-{0}.{1}.{2}.{3}' -f $vi.FileMajorPart,$vi.FileMinorPart,$vi.FileBuildPart,$vi.FilePrivatePart
     $commonSeed.system=@{declined_model_preview_requirements=@($token)}
     Write-Host ("Seeded this fixture's optional Explorer preview choice: "+$token)
   }else{Write-Host 'No preview DLL version resource identified; no prompt suppressed'}
 }else{Write-Host 'Optional Explorer preview DLL absent; no prompt preference seeded'}
 [IO.File]::WriteAllText("$cfg/kicad_common.json",($commonSeed|ConvertTo-Json -Depth 4))
 [IO.File]::WriteAllText("$cfg/kicad.json",'{"system":{"check_for_kicad_updates":false},"pcm":{"check_for_updates":false}}')
 foreach($n in @('sym-lib-table','fp-lib-table')){Copy-Item -LiteralPath "$test/share/kicad/template/$n" -Destination "$cfg/$n"}
 [IO.File]::WriteAllText("$cfg/design-block-lib-table",'(design_block_lib_table (version 7))')
 $fixture=Join-Path $root 'gui-fixture';New-Item -ItemType Directory -Path $fixture |Out-Null
 Get-ChildItem -LiteralPath "$test/qa/data/cli/basic_test" -File|Copy-Item -Destination $fixture
 $uiFailures=@()
 try{Observe 'kicad.exe' @() '^ALAM CAD(?: 11\.0)?$' 'Seeded manager'}catch{$uiFailures+='Manager: '+$_.Exception.Message}
 try{Observe 'pcbnew.exe' @(('"{0}"' -f "$fixture/basic_test.kicad_pcb")) '^basic_test(?: [^\r\n]*)?ALAM CAD PCB Editor$' 'PCB fixture editor'}catch{$uiFailures+='PCB editor: '+$_.Exception.Message}
 try{Observe 'eeschema.exe' @(('"{0}"' -f "$fixture/basic_test.kicad_sch")) '^basic_test(?: [^\r\n]*)?ALAM CAD Schematic Editor$' 'Schematic fixture editor'}catch{$uiFailures+='Schematic editor: '+$_.Exception.Message}
 if($uiFailures.Count){throw ($uiFailures -join '; ')}
 'CLEAN PACKAGE SMOKE PASSED: native windows visible, not GPU qualification, live Codex, or FPGA proof.'; return
}
$job="D:\alam-$($env:GITHUB_RUN_ID)-$($env:GITHUB_RUN_ATTEMPT)"
if($job -notmatch '^D:\\alam-[0-9]+-[0-9]+$'){throw 'Bad disposable path'}
$src="$job/s";$vcpkg="$job/v";$build="$job/b";$stage="$job/stage"
$vswhere=Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
$vs=& $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if(!$vs){throw 'Missing native MSVC'}
$env:VSCMD_SKIP_SENDTELEMETRY='1'
& "$vs/Common7/Tools/Launch-VsDevShell.ps1" -SkipAutomaticLocation -Arch amd64 -HostArch amd64
$env:VCPKG_PLATFORM_TOOLSET='v142'; $env:VCPKG_DISABLE_METRICS='1'
$env:VCPKG_MAX_CONCURRENCY='2'; $env:CMAKE_BUILD_PARALLEL_LEVEL='2'
$env:VCPKG_BINARY_SOURCES='clear;nuget,https://gitlab.com/api/v4/projects/27426693/packages/nuget/index.json,read'
$env:VCPKG_ROOT=$vcpkg
if($Mode -eq 'EditQA'){
 if(!(Test-Path -LiteralPath "$build/CMakeCache.txt")){throw 'Need same fresh VM and native build first'}
 Space 12
 $actual=(& git -C $src rev-parse HEAD)
 if($LASTEXITCODE -ne 0 -or $actual -cne $sourceCommit){throw 'QA source revision mismatch'}
 $actualTree=(& git -C $src rev-parse 'HEAD^{tree}')
 if($LASTEXITCODE -ne 0 -or $actualTree -cne $sourceTree){throw 'QA source tree mismatch'}
 Run cmake @('-S',$src,'-B',$build,'-DKICAD_BUILD_QA_TESTS=ON','-DALAM_CAD_ENABLE_EDIT_REHEARSAL_QA=ON','-DALAM_CAD_ENABLE_NATIVE_SILK_V2_QA=OFF')
 $env:PATH="$stage/bin;$build/vcpkg_installed/x64-windows/bin;$env:PATH"
 $env:KICAD_QA_DATA_PATH="$src/qa/data/"
 # Keep experimental live-edit injection out of the shipped app. This run exercises detached editor
 # policy plus a real read/write jobset roundtrip in temporary QA storage, not interactive GUI Undo.
 foreach($pair in @(@('qa_pcbnew','AlamDetachedSilkMove'),@('qa_common','JobExportPcb3d'))){
   $target=$pair[0];$suite=$pair[1]
   Run cmake @('--build',$build,'--parallel','2','--target',$target)
   $qa=@(Get-ChildItem -LiteralPath $build -Filter "$target.exe" -File -Recurse)
   if($qa.Count -ne 1){throw "Expected exactly one built $target.exe"}
   Run ($qa[0].FullName) @("--run_test=$suite",'--log_level=test_suite','--report_level=detailed')
 }
 # The ordinary candidate was already staged and archived with the live writer OFF.
 # Compile/link an isolated fixture-only module in build/, after the read-only candidate tests.
 # Never install, package, register, or copy this QA-enabled module into the candidate.
 Run cmake @('-S',$src,'-B',$build,'-DALAM_CAD_ENABLE_NATIVE_SILK_V2_QA=ON')
 Run cmake @('--build',$build,'--parallel','2','--target','pcbnew_kiface')
 'Detached edit/revert and 3D exporter jobset roundtrip passed. QA-only native V2/V3 handler compiled and linked separately; no live GUI gesture/Undo is claimed.';return
}
Space 55
if(Test-Path -LiteralPath $job){throw 'Fresh D: workspace required'}
New-Item -ItemType Directory -Path $job|Out-Null
foreach($n in @('tmp','downloads','registry','nuget','http')){New-Item -ItemType Directory -Path "$job/$n"|Out-Null}
$env:TEMP="$job/tmp";$env:TMP=$env:TEMP
$env:VCPKG_DOWNLOADS="$job/downloads";$env:X_VCPKG_REGISTRIES_CACHE="$job/registry"
$env:NUGET_PACKAGES="$job/nuget";$env:NUGET_HTTP_CACHE_PATH="$job/http"
Checkout $sourceUrl $sourceCommit $src
Checkout 'https://github.com/microsoft/vcpkg.git' $vcpkgVersion $vcpkg
$reg=Get-Content -LiteralPath "$src/Astra-Handoff/CAPABILITY-REGISTER.json" -Raw|ConvertFrom-Json
if($reg.source_revision -cne $up -or @($reg.operations).Count -lt 1){throw 'Wrong engineering capability registry baseline or empty register'}
foreach($op in $reg.operations){foreach($f in @($op.paths)+@($op.tests)){
 if($f -isnot [string] -or [IO.Path]::IsPathRooted($f) -or $f -match '(?:^|[/\\])\.\.(?:[/\\]|$)|:' -or !(Test-Path -LiteralPath (Join-Path $src $f))){throw 'Invalid or missing registered source/test path'}
}}
MustExist $src @('pcbnew/render_job_raster.h','include/alam_cad_branding.h','resources/alam-brand/art-sha256.json','resources/alam-brand/verify.py','Astra-Handoff/Windows-Cloud/model-packs/provision.py','alam-cad/editing/placement_policy_v3.h','alam-cad/mcp_stdio/engineering.py')
Run python.exe @('-I','-B',"$src/resources/alam-brand/verify.py")
# The official Windows package recorded the CRLF checkout of this two-line triplet.
# Verify BOTH byte forms, then let vcpkg compute/check every actual ABI itself.
New-Item -ItemType Directory -Path "$job/triplets" | Out-Null
$tfile=Join-Path $job 'triplets/x64-windows.cmake'
Assert-PinnedText $src $sourceCommit 'tools/custom_vcpkg_triplets/x64-windows.cmake' 'f1197cdd4ae8651fee6f99c6dee808d6afd535d125bd234818441c320fc1edc2' $tfile
if((Get-FileHash -LiteralPath $tfile).Hash -ne 'ea8165831374f113461b291848a8ac0301d89f80cb0b7c5f54789e89b476b6c6'){throw 'Triplet does not match official Windows checkout'}
Run "$vcpkg/bootstrap-vcpkg.bat" @('-disableMetrics')
# Exercise independent local native editing rules first; don't present this as live editor Undo.
foreach($policy in @('test_policy','test_silk_v2','test_placement_v3')){
 Run cl.exe @('/nologo','/std:c++17','/EHsc',"/Fo$job/$policy.obj","/Fe$job/$policy.exe","$src/alam-cad/editing/$policy.cpp")
 Run "$job/$policy.exe" @()
}
$restore='--only-binarycaching;--x-abi-tools-use-exact-versions'
$ver=(git -C $src rev-parse HEAD).Trim();if($ver -ne $sourceCommit){throw 'Source revision moved'}
Run cmake @('-S',$src,'-B',$build,'-G','Ninja','-DCMAKE_BUILD_TYPE=Release',"-DCMAKE_INSTALL_PREFIX=$stage","-DCMAKE_TOOLCHAIN_FILE=$vcpkg/scripts/buildsystems/vcpkg.cmake","-DVCPKG_OVERLAY_TRIPLETS=$job/triplets",'-DVCPKG_TARGET_TRIPLET=x64-windows','-DVCPKG_HOST_TRIPLET=x64-windows',"-DVCPKG_INSTALL_OPTIONS=$restore",'-DKICAD_BUILD_QA_TESTS=OFF','-DALAM_CAD_ENABLE_NATIVE_SILK_V2_QA=OFF','-DKICAD_BUILD_I18N=ON')
Space 12
Run cmake @('--build',$build,'--parallel','2')
Space 7
Run cmake @('--install',$build)
# Runtime staging mirrors Start-Prepare-Package in the pinned Windows builder listed in BUILD-IDENTITY.
# Never invoke its -Build (would replace the fork) or -Env (downloads unrelated signing toolchain).
$deps="$build/vcpkg_installed/x64-windows"
MustExist $deps @('bin','etc','lib/ngspice','share/locale')
Get-ChildItem -LiteralPath "$deps/bin" -File -Filter '*.dll'|Where-Object Name -NotIn @('SPIRV-Tools-shared.dll','vulkan-1.dll')|Copy-Item -Destination "$stage/bin"
foreach($folder in @('etc','lib/ngspice','share/locale')){
 $to="$stage/$folder";New-Item -ItemType Directory -Force $to|Out-Null
 Get-ChildItem -LiteralPath "$deps/$folder" -Force | Copy-Item -Destination $to -Recurse -Force
}
Get-ChildItem -LiteralPath "$stage/lib/ngspice" -Filter '*64.cm' -File|ForEach-Object {Rename-Item -LiteralPath $_.FullName -NewName ($_.Name -replace '64\.cm$','.cm')}
if(Test-Path "$deps/tools/libxslt/xsltproc.exe"){Copy-Item "$deps/tools/libxslt/xsltproc.exe" "$stage/bin"}
MustExist $stage @('bin/kicad.exe','bin/kicad-cli.exe','bin/eeschema.exe','bin/pcbnew.exe','bin/gerbview.exe')
Push-Location $job
try{
 # Include redistributable CRT DLLs app-local; never install VC runtime on the user's PC.
 $crt=Get-ChildItem (Join-Path $env:VCToolsRedistDir 'x64') -Directory -Filter 'Microsoft.VC*.CRT' | Select-Object -First 1
 if(!$crt){throw 'VC++ redistributable DLL set missing'}
 Get-ChildItem -LiteralPath $crt.FullName -File -Filter '*.dll' | Copy-Item -Destination "$stage/bin"
 $env:PATH="$stage/bin;$env:PATH"
 $env:PYTHONUTF8='1'
 $libs=[ordered]@{'kicad-symbols'='63659d9742145fe38f5a04081971d3ca3944c313';'kicad-footprints'='eccfd9e53926f0d28096f0b80a9e49ecb21f19f5';'kicad-templates'='3ed4538b0f965d821df63a5fffc4441e723cfe7f'}
 foreach($l in $libs.Keys){
   $lib=Join-Path $job $l; Checkout "https://gitlab.com/kicad/libraries/$l.git" $libs[$l] $lib
   if($l -eq 'kicad-symbols'){
    # Preserve native CMake OUTPUT/DEPENDS/--table/install contract. One input root avoids cmd.exe 8191-byte limit.
    $cm=Join-Path $lib 'CMakeLists.txt'
    Assert-PinnedText $lib $libs[$l] 'CMakeLists.txt' '977599137f0e1666f5b0b0cbff8d3b792b08233980b1e2d49e7fcf93b42d7626'
    Assert-PinnedText $lib $libs[$l] 'tools/kicad_lib_pack.py' 'd8143432d68dac80f1ec55eaae52d774939ad4c43d96a8a7e28f1ad98ed5c75b'
    $recipe=[IO.File]::ReadAllText($cm);$needle='--input ${input_libs}'
    if(([regex]::Matches($recipe,[regex]::Escape($needle))).Count -ne 1){throw 'Expected single symbol invocation'}
    [IO.File]::WriteAllText($cm,$recipe.Replace($needle,'--input "${CMAKE_CURRENT_SOURCE_DIR}"'),[Text.UTF8Encoding]::new($false))
   }
   Run cmake @('-S',$lib,'-B',"$lib/b",'-G','Ninja',"-DCMAKE_INSTALL_PREFIX=$stage",'-DKICAD_PACK_SYM_LIBRARIES=ON')
   Run cmake @('--build',"$lib/b",'--parallel','2')
   Run cmake @('--install',"$lib/b")
   $lic=Get-ChildItem $lib -File | Where-Object Name -Match '^(LICENSE|COPYING)'
   if(!$lic){throw "Library license not found: $l"}
   $to=New-Item -ItemType Directory -Force "$stage/licenses/$l"; $lic | Copy-Item -Destination $to.FullName
 }
 Check-Tables $stage -Rebase
 $notice=Get-ChildItem $src -File | Where-Object Name -Match '^(LICENSE|AUTHORS)'
 $to=New-Item -ItemType Directory -Force "$stage/licenses/kicad";$notice | Copy-Item -Destination $to.FullName
 Copy-Item "$src/LICENSE.README" "$stage/COPYRIGHT.txt"
 $vshare="$build/vcpkg_installed/x64-windows/share"
 foreach($license in Get-ChildItem $vshare -Recurse -File -Filter 'copyright'){
   $rel=$license.FullName.Substring($vshare.Length+1)
   $dest=Join-Path "$stage/licenses/vcpkg" $rel
   New-Item -ItemType Directory -Force (Split-Path -Parent $dest) | Out-Null; Copy-Item -LiteralPath $license.FullName -Destination $dest
 }
 # Copy only immutable, regular Git blobs in the source-locked runtime; never copy developer
 # worktrees, caches, home directories or a user's journal DB/sidecars. Refuse rather than omit.
 @'
import hashlib, os, pathlib, re, subprocess, sys
src, commit, dst = pathlib.Path(sys.argv[1]),sys.argv[2],pathlib.Path(sys.argv[3])
tree=subprocess.check_output(["git","-C",str(src),"ls-tree","-rz",commit,"--","alam-cad/"])
files=[]
for row in tree.rstrip(b"\0").split(b"\0"):
    meta,path=row.split(b"\t",1); mode,typ,h=meta.split()
    rel=pathlib.PurePosixPath(path.decode("utf-8"))
    if mode not in (b"100644",b"100755") or typ!=b"blob" or rel.parts[0]!="alam-cad" or any(x in (".","..") or ":" in x or "\\" in x for x in rel.parts): raise SystemExit("Unexpected runtime member")
    name=rel.name.casefold()
    forbidden={".git","__pycache__",".venv","node_modules","journals","private","secrets"}
    ext={".db",".sqlite",".sqlite3",".wal",".shm",".log",".jsonl",".pem",".pfx",".key",".pyc",".exe",".dll"}
    if any(x.casefold() in forbidden for x in rel.parts) or name.startswith(".env") or re.search(r"\.(sqlite3?|db)(?:[-.](?:wal|shm|journal|bak))?$",name) or rel.suffix.casefold() in ext: raise SystemExit("Private/generated material found in source-locked runtime: "+str(rel))
    raw=subprocess.check_output(["git","-C",str(src),"cat-file","blob",h.decode()])
    if raw.startswith(b"SQLite format 3\x00") or len(raw)>16*1024*1024 or hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()!=h.decode(): raise SystemExit("Unverified or disallowed runtime content: "+str(rel))
    files.append((rel,raw))
if not files or (dst/"alam-cad").exists(): raise SystemExit("Refusing empty or pre-existing ALAM runtime")
for rel,raw in files:
    target=dst.joinpath(*rel.parts);target.parent.mkdir(parents=True,exist_ok=True)
    with target.open("xb") as f:f.write(raw)
print("Copied "+str(len(files))+" source-locked ALAM CAD runtime/documentation/fixture files.")
'@ | & python.exe -I -B - $src $sourceCommit $stage
 if($LASTEXITCODE -ne 0){throw 'Source-locked runtime staging failed'}
 Copy-Item -LiteralPath "$src/Astra-Handoff/CAPABILITY-REGISTER.json" -Destination "$stage/CAPABILITY-REGISTER.json"
 Copy-Item -LiteralPath "$src/Astra-Handoff/CAPABILITY-REGISTER-V2.json" -Destination "$stage/CAPABILITY-REGISTER-V2.json"
 Copy-Item -LiteralPath $lockPath -Destination "$stage/SOURCE-LOCK.json"
 $ft=New-Item -ItemType Directory -Force "$stage/qa/data/cli/basic_test"
 $gold='qa/data/cli/basic_test/basic_test.erc.json'
 $goldSha='645a30ea0acce4820f30f0b0398e4d0ea6dd1eae3906a47965cf6a6a5b7bb23d'
 Assert-PinnedText $src $sourceCommit $gold $goldSha
 # Store canonical bytes regardless of checkout LF/CRLF policy, then verify the exact staged file.
 Run python.exe @('-I','-c','import pathlib,subprocess,sys; pathlib.Path(sys.argv[4]).write_bytes(subprocess.check_output(["git","-C",sys.argv[1],"cat-file","blob",sys.argv[2]+":"+sys.argv[3]]))',$src,$sourceCommit,$gold,"$stage/$gold")
 if((Get-FileHash -LiteralPath "$stage/$gold").Hash -ine $goldSha){throw 'Staged ERC reference does not match upstream'}
 foreach($ext in @('kicad_pro','kicad_sch','kicad_pcb')){
   $file="qa/data/cli/basic_test/basic_test.$ext"
   Run python.exe @('-I','-B','-c','import pathlib,subprocess,sys; pathlib.Path(sys.argv[4]).write_bytes(subprocess.check_output(["git","-C",sys.argv[1],"cat-file","blob",sys.argv[2]+":"+sys.argv[3]]))',$src,$sourceCommit,$file,"$stage/$file")
 }
 foreach($file in @('demos/complex_hierarchy/complex_hierarchy.kicad_pro','demos/complex_hierarchy/complex_hierarchy.kicad_pcb','qa/data/downgrade/golden/current/modern_metadata.kicad_pcb')){
   $dest=Join-Path $stage $file
   New-Item -ItemType Directory -Force (Split-Path -Parent $dest) | Out-Null
   Run python.exe @('-I','-B','-c','import pathlib,subprocess,sys; pathlib.Path(sys.argv[4]).write_bytes(subprocess.check_output(["git","-C",sys.argv[1],"cat-file","blob",sys.argv[2]+":"+sys.argv[3]]))',$src,$sourceCommit,$file,$dest)
 }
 $resistor='qa/data/pcbnew/step_embedded_alternates/R_1206_3216Metric.step.gz'
 if((Get-FileHash -LiteralPath "$src/$resistor").Hash -ine 'b6947fd966d96de42ae299772233d29a6b0262ecd28cbedd4662026154dfa389'){throw 'Wrong stock 3D QA resistor'}
 New-Item -ItemType Directory -Force (Split-Path "$stage/$resistor") | Out-Null
 Copy-Item -LiteralPath "$src/$resistor" -Destination "$stage/$resistor"
 # Python NuGet is relocatable; verify package against the NuGet catalog's SHA-512, then install only locked wheels.
 $pkg="$job/python312.zip"
 Invoke-WebRequest 'https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg' -UseBasicParsing -OutFile $pkg
 $expected=[BitConverter]::ToString([Convert]::FromBase64String('u9pNz2iKlCEbYtUJaKkbOPMF0LjR7NkCafdKhvigpPzrt8oWKgdTpHaR6z3wyWQAm9PYGUxv0Zr66NX9AeHMDw==')).Replace('-','')
 if((Get-FileHash $pkg -Algorithm SHA512).Hash -ne $expected){throw 'Python runtime digest mismatch'}
 Expand-Archive $pkg "$job/python312"
 Copy-Item "$job/python312/tools" "$stage/mcp-python" -Recurse
 $py="$stage/mcp-python/python.exe"
 # NuGet CPython is an embeddable CI distribution. Install its locked dependencies
 # with the runner's pip targeting precisely that relocated Python site-packages.
 $hostPy=(Get-Command python.exe -ErrorAction Stop).Source
 Run $hostPy @('-I','-m','pip','--isolated','--python',$py,'install','--index-url','https://pypi.org/simple','--only-binary=:all:','--require-hashes','--no-cache-dir','-r',"$stage/alam-cad/mcp_stdio/requirements-win-py312.lock")
 # Ship the two precisely bounded official packs, never the complete upstream repository.
 $mp=Join-Path $src 'Astra-Handoff/Windows-Cloud/model-packs'
 $mt=New-Item -ItemType Directory -Path "$stage/model-packs" -ErrorAction Stop
 foreach($f in @('provision.py','official-models.json','official-cm5.json','README.md')){Copy-Item -LiteralPath (Join-Path $mp $f) -Destination $mt.FullName}
 Run $py @('-I','-B',"$stage/model-packs/provision.py",'install','--pack','reference','--pack','four-layer','--root',"$stage/share/kicad/3dmodels")
 Run $py @('-I','-B',"$stage/model-packs/provision.py",'verify','--pack','reference','--pack','four-layer','--root',"$stage/share/kicad/3dmodels")
 $identity=@{source_repo=$sourceUrl;upstream=$up;source_commit=$sourceCommit;source_tree=$sourceTree;builder=$builderVersion;vcpkg=$vcpkgVersion;libraries=$libs;host='Windows x64';package='Portable release candidate; no code signing. Selected official reference and four-layer 3D model data included; complete 3D library not included.'}
 $identity | ConvertTo-Json -Depth 4 | Set-Content "$stage/BUILD-IDENTITY.json" -Encoding UTF8
 @('ALAM CAD Windows x64: extract the whole ZIP, then run bin\kicad.exe.','The application is unsigned. Reference and four-layer 3D model data are included. For the optional CM5 model pack, see model-packs/README.md; the full 3D catalog is not included.','Local MCP: run mcp-python\python.exe -I -B alam-cad\mcp_stdio\server.py. Optional project evidence is read-only and off by default.','See alam-cad\mcp_stdio\README.md to allowlist saved designs. No live editor write support.') | Set-Content "$stage/START-HERE.txt" -Encoding UTF8
 Space 3
 New-Item -ItemType Directory -Path $release | Out-Null
 Push-Location $stage
 try {Run 7z @('a','-tzip','-mx=3',$archive,'.\*')} finally {Pop-Location}
 if((Get-Item $archive).Length -gt 1750MB){throw 'Bundle exceeds the approved 1750 MiB candidate size gate; no upload or partial product'}
 (Get-FileHash $archive).Hash | Set-Content $manifest -Encoding ASCII
} finally {Pop-Location}
