# SPDX-License-Identifier: GPL-3.0-or-later
# Upload only into the specifically authorized private repository; no local execution.
param([ValidateSet('Build','Smoke','EditQA')][string]$Mode='Build')
$ErrorActionPreference='Stop'
if($env:GITHUB_ACTIONS -ne 'true' -or $env:GITHUB_EVENT_NAME -ne 'workflow_dispatch' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or $env:RUNNER_OS -ne 'Windows' -or $env:RUNNER_ARCH -ne 'X64' -or $env:ImageOS -ne 'win22' -or $env:GITHUB_REPOSITORY -ine 'Omnicode786/alam-cad-windows-build'){throw 'Private approved GitHub-hosted Windows repository only'}
$event=Get-Content -LiteralPath $env:GITHUB_EVENT_PATH -Raw|ConvertFrom-Json
if(!$event.repository.private -or $env:GITHUB_REF -ne ('refs/heads/'+$event.repository.default_branch) -or $env:ALAM_INCLUDED_ONLY -ne 'true'){throw 'Private default branch and explicit free-only confirmation required'}
$here=$PSScriptRoot
$root=(Resolve-Path -LiteralPath $env:GITHUB_WORKSPACE).Path
if([IO.Path]::GetPathRoot($root) -ine 'D:\'){throw 'Expected fresh workspace on D:, not user/system disk'}
$up='1f667ac525d6b29f66e28f75daefec7ee619c571'
$checkpoint='e32e91311edddf724db754602f2acd6a40c5ce9d'
$builderVersion='f8a086c150f104b1332c3c4b766fe18863371ddf'
$vcpkgVersion='0e5eb43501dab17aa055dd54bd7a8c018f330fe2'
$overlayHash='ECDF3D589A1EC085C4DFB15F244702BFE99A8215B17A324806FCE08C24C26CB1'
function Run([string]$Program,[string[]]$Arguments){ & $Program @Arguments; if ($LASTEXITCODE -ne 0){throw "$Program failed with $LASTEXITCODE"} }
function Space([int]$n){$v=(Get-Item -LiteralPath $root).PSDrive.Free; if($v -lt [int64]$n*1GB){throw "Requires $n GiB free on workspace; found $([math]::Round($v/1GB,1))."}}
function Checkout([string]$url,[string]$rev,[string]$dir){
 Run git @('init','--quiet',$dir)
 Run git @('-C',$dir,'-c','gc.auto=0','fetch','--quiet','--no-tags','--depth=1',$url,$rev)
 if($rev -eq $up){
   # The one upstream symlink points outside the checkout to a Linux CI absolute path.
   # Preserve its exact Git blob as an inert text pointer on Windows, never follow it.
   $links=@(git -C $dir ls-tree -r FETCH_HEAD | Where-Object {$_ -match '^120000 '})
   if($LASTEXITCODE -ne 0 -or $links.Count -ne 1 -or $links[0] -notmatch '^120000 blob c4ee07d69e1d221a78751c577978fbeb01d13004\s+qa/tests/resources$'){throw 'Unexpected upstream symlink layout'}
   Run git @('-C',$dir,'config','--local','core.symlinks','false')
 }
 # Match the proven public Windows dependency probe for the *vcpkg tool repo*.
 # Other repos still get their pinned tracked content; .gitattributes can select host EOL.
 $autocrlf=if($rev -eq $vcpkgVersion){'true'}else{'false'}
 Run git @('-C',$dir,'config','--local','core.autocrlf',$autocrlf)
 Run git @('-C',$dir,'-c','core.longpaths=true','checkout','--quiet','--detach','FETCH_HEAD')
 if ((git -C $dir rev-parse HEAD).Trim() -ne $rev){throw 'Pinned source mismatch'}
 if($rev -eq $up){
   $stub=Get-Item -LiteralPath "$dir/qa/tests/resources"
   if(($stub.Attributes -band [IO.FileAttributes]::ReparsePoint) -or [IO.File]::ReadAllText($stub.FullName) -cne '/work/qa/resources' -or !(Test-Path -LiteralPath "$dir/qa/resources/windows/fonts" -PathType Container)){throw 'Expected inert QA resource pointer plus actual checked-in Windows resources'}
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
  if($hits.Count -lt 2 -or !$data.Contains($new+$row[3])){throw "Missing representative stock library in $table"}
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
 $id=Get-Content "$test/BUILD-IDENTITY.json" -Raw | ConvertFrom-Json
 if($id.checkpoint -ne $checkpoint -or $id.upstream -ne $up -or $id.overlay -ne $overlayHash){throw 'Incorrect release identity'}
 $env:KICAD_CONFIG_HOME=Join-Path $root 'clean-settings'
 $env:PYTHONPATH=$null; $env:PYTHONHOME=$null
 $env:ALAM_NATIVE_KICAD_CLI=Join-Path $test 'bin/kicad-cli.exe'
 $env:PATH="$env:SystemRoot\system32;$env:SystemRoot"
 $v=(& $env:ALAM_NATIVE_KICAD_CLI version --format commit | Out-String).Trim()
 if($LASTEXITCODE -ne 0 -or $v -notmatch [regex]::Escape($id.source_commit.Substring(0,10))){throw "Wrong CLI commit or loader failure: $v"}
 $py=Join-Path $test 'mcp-python/python.exe'
 foreach($f in @('mcp_stdio/test_stdio.py','mcp_stdio/test_native_stdio.py','project_memory/test_journal.py','project_memory/test_memory_stdio.py')){Run $py @('-I','-B',"$test/alam-cad/$f")}
 Check-Tables $test
 function Observe([string]$Exe,[string[]]$ArgList,[string]$Pattern,[string]$Which){
   $opts=@{FilePath=(Join-Path "$test/bin" $Exe);WorkingDirectory=$test;PassThru=$true}
   if($ArgList.Count){$opts.ArgumentList=$ArgList}
   $p=Start-Process @opts
   try{
     $last='';$matched=$false
     for($i=0;$i -lt 60;$i++){
       Start-Sleep -Seconds 1;$p.Refresh()
       if($p.HasExited){throw "$Which exited prematurely: $($p.ExitCode)"}
       if($p.MainWindowHandle -ne 0){$last=$p.MainWindowTitle;if($last -match $Pattern){Write-Host ("$Which observed: "+$last);$matched=$true;break}}
     }
     if(!$matched){throw "$Which not observed on hosted desktop, last title: $last. No claim of GUI pass."}
   }finally{if(!$p.HasExited){$p.Kill();$p.WaitForExit()};$p.Dispose()}
 }
 # Pristine, separate profile. A visible setup dialog is evidence for setup, not the manager.
 $env:KICAD_CONFIG_HOME=Join-Path $root 'fresh-ui-settings'
 Observe 'kicad.exe' @() '^ALAM CAD Setup$' 'First-run wizard'
 # Fabricate only this CI account's test profile according to the native wizard providers.
 # Do not send update checks or telemetry; do not use any existing user configuration or project.
 $env:KICAD_CONFIG_HOME=Join-Path $root 'fixture-ui-settings';$cfg=Join-Path $env:KICAD_CONFIG_HOME '11.0'
 New-Item -ItemType Directory -Path $cfg -Force |Out-Null
 [IO.File]::WriteAllText("$cfg/kicad_common.json",'{"do_not_show_again":{"data_collection_prompt":true,"update_check_prompt":true}}')
 [IO.File]::WriteAllText("$cfg/kicad.json",'{"system":{"check_for_kicad_updates":false},"pcm":{"check_for_updates":false}}')
 foreach($n in @('sym-lib-table','fp-lib-table')){Copy-Item -LiteralPath "$test/share/kicad/template/$n" -Destination "$cfg/$n"}
 [IO.File]::WriteAllText("$cfg/design-block-lib-table",'(design_block_lib_table (version 7))')
 $fixture=Join-Path $root 'gui-fixture';New-Item -ItemType Directory -Path $fixture |Out-Null
 Get-ChildItem -LiteralPath "$test/qa/data/cli/basic_test" -File|Copy-Item -Destination $fixture
 Observe 'kicad.exe' @() '^ALAM CAD(?: 11\.0)?$' 'Seeded manager'
 Observe 'pcbnew.exe' @(('"{0}"' -f "$fixture/basic_test.kicad_pcb")) 'basic_test.*PCB Editor' 'PCB fixture editor'
 Observe 'eeschema.exe' @(('"{0}"' -f "$fixture/basic_test.kicad_sch")) 'basic_test.*Schematic Editor' 'Schematic fixture editor'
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
 Run cmake @('-S',$src,'-B',$build,'-DKICAD_BUILD_QA_TESTS=ON','-DALAM_CAD_ENABLE_EDIT_REHEARSAL_QA=ON')
 Run cmake @('--build',$build,'--parallel','2','--target','qa_pcbnew')
 $qa=@(Get-ChildItem -LiteralPath $build -Filter qa_pcbnew.exe -Recurse -File)
 if($qa.Count -ne 1){throw 'Expected exactly one native qa_pcbnew executable'}
 $env:PATH="$stage/bin;$build/vcpkg_installed/x64-windows/bin;$env:PATH"
 $env:KICAD_QA_DATA_PATH="$src/qa/data/"
 Run ($qa[0].FullName) @('--run_test=AlamDetachedSilkMove','--log_level=test_suite')
 'Native detached edit/revert rehearsal passed; this does not test editor Undo.';return
}
Space 55
if(Test-Path -LiteralPath $job){throw 'Fresh D: workspace required'}
New-Item -ItemType Directory -Path $job|Out-Null
foreach($n in @('tmp','downloads','registry','nuget','http')){New-Item -ItemType Directory -Path "$job/$n"|Out-Null}
$env:TEMP="$job/tmp";$env:TMP=$env:TEMP
$env:VCPKG_DOWNLOADS="$job/downloads";$env:X_VCPKG_REGISTRIES_CACHE="$job/registry"
$env:NUGET_PACKAGES="$job/nuget";$env:NUGET_HTTP_CACHE_PATH="$job/http"
Checkout 'https://gitlab.com/kicad/code/kicad.git' $up $src
Checkout 'https://github.com/microsoft/vcpkg.git' $vcpkgVersion $vcpkg
$encoded=Join-Path $here 'source-overlay.zip.b64'
if((Get-Item -LiteralPath $encoded).Length -gt 185000){throw 'Unexpected encoded size'}
$overlay=Join-Path $job 'source-overlay.zip'
$overlayBytes=[Convert]::FromBase64String([IO.File]::ReadAllText($encoded))
if($overlayBytes.Length -ne 132375){throw 'Unexpected decoded size'}
[IO.File]::WriteAllBytes($overlay,$overlayBytes)
if((Get-FileHash -LiteralPath $overlay).Hash -ne $overlayHash){throw 'Overlay digest changed'}
$man=Get-Content "$here/overlay-manifest.json" -Raw|ConvertFrom-Json
if($man.upstream -ne $up -or $man.checkpoint -ne $checkpoint -or $man.overlay -ne $overlayHash -or @($man.members.psobject.Properties).Count -ne 31){throw 'Wrong overlay manifest'}
Expand-Archive -LiteralPath $overlay -DestinationPath $src -Force
foreach($kv in $man.members.psobject.Properties){
 if((Get-FileHash -LiteralPath (Join-Path $src $kv.Name)).Hash -ne $kv.Value){throw "Overlay file mismatch: $($kv.Name)"}
 Run git @('-C',$src,'add','--',$kv.Name)
}
Run git @('-C',$src,'-c','user.name=ALAM CAD Build','-c','user.email=build@localhost','-c','commit.gpgsign=false','commit','-qm',"Release source from $checkpoint")
$sourceCommit=(git -C $src rev-parse HEAD).Trim()
if(@(git -C $src diff --name-only $up HEAD).Count -ne 31){throw 'Wrong merged revision'}
$reg=Get-Content -LiteralPath "$src/Astra-Handoff/CAPABILITY-REGISTER.json" -Raw|ConvertFrom-Json
if($reg.source_revision -ne $up -or $reg.operations.Count -ne 66){throw 'Wrong capability registry'}
foreach($op in $reg.operations){foreach($f in @($op.paths)+@($op.tests)){if(!(Test-Path -LiteralPath (Join-Path $src $f))){throw "Missing registered path $f"}}}
# The official Windows package recorded the CRLF checkout of this two-line triplet.
# Verify BOTH byte forms, then let vcpkg compute/check every actual ABI itself.
New-Item -ItemType Directory -Path "$job/triplets" | Out-Null
$tfile=Join-Path $job 'triplets/x64-windows.cmake'
Assert-PinnedText $src $up 'tools/custom_vcpkg_triplets/x64-windows.cmake' 'f1197cdd4ae8651fee6f99c6dee808d6afd535d125bd234818441c320fc1edc2' $tfile
if((Get-FileHash -LiteralPath $tfile).Hash -ne 'ea8165831374f113461b291848a8ac0301d89f80cb0b7c5f54789e89b476b6c6'){throw 'Triplet does not match official Windows checkout'}
Run "$vcpkg/bootstrap-vcpkg.bat" @('-disableMetrics')
# Exercise independent local native editing rules first; don't present this as live editor Undo.
Run cl.exe @('/nologo','/std:c++17','/EHsc',"/Fo$job/policy.obj","/Fe$job/policy.exe","$src/alam-cad/editing/test_policy.cpp")
Run "$job/policy.exe" @()
$restore='--only-binarycaching;--x-abi-tools-use-exact-versions'
if($env:ALAM_DEPENDENCIES -eq 'build-missing'){ $restore='--clean-after-build;--x-abi-tools-use-exact-versions' }
elseif($env:ALAM_DEPENDENCIES -ne 'cache-only'){throw 'Unknown dependency policy'}
$ver=(git -C $src rev-parse HEAD).Trim();if($ver -ne $sourceCommit){throw 'Source revision moved'}
Run cmake @('-S',$src,'-B',$build,'-G','Ninja','-DCMAKE_BUILD_TYPE=Release',"-DCMAKE_INSTALL_PREFIX=$stage","-DCMAKE_TOOLCHAIN_FILE=$vcpkg/scripts/buildsystems/vcpkg.cmake","-DVCPKG_OVERLAY_TRIPLETS=$job/triplets",'-DVCPKG_TARGET_TRIPLET=x64-windows','-DVCPKG_HOST_TRIPLET=x64-windows',"-DVCPKG_INSTALL_OPTIONS=$restore",'-DKICAD_BUILD_QA_TESTS=OFF','-DKICAD_BUILD_I18N=ON')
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
 Copy-Item "$src/alam-cad" "$stage/alam-cad" -Recurse
 Copy-Item "$src/Astra-Handoff/CAPABILITY-REGISTER.json" "$stage/CAPABILITY-REGISTER.json"
 Copy-Item "$here/overlay-manifest.json" "$stage/OVERLAY-MANIFEST.json"
 $ft=New-Item -ItemType Directory -Force "$stage/qa/data/cli/basic_test"
 Get-ChildItem "$src/qa/data/cli/basic_test/basic_test.kicad_*" | Copy-Item -Destination $ft.FullName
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
 $identity=@{checkpoint=$checkpoint;upstream=$up;overlay=$overlayHash;source_commit=$sourceCommit;builder=$builderVersion;vcpkg=$vcpkgVersion;libraries=$libs;host='Windows x64';package='Portable release candidate; no code signing. Optional 3D model library not included.'}
 $identity | ConvertTo-Json -Depth 4 | Set-Content "$stage/BUILD-IDENTITY.json" -Encoding UTF8
 @('ALAM CAD Windows x64: extract the whole ZIP, then run bin\kicad.exe.','The application is unsigned. Optional full 3D model libraries are not included.','Local MCP: run mcp-python\python.exe -I -B alam-cad\mcp_stdio\server.py. Optional project evidence is read-only and off by default.','See alam-cad\mcp_stdio\README.md to allowlist saved designs. No live editor write support.') | Set-Content "$stage/START-HERE.txt" -Encoding UTF8
 Space 3
 New-Item -ItemType Directory -Path $release | Out-Null
 Push-Location $stage
 try {Run 7z @('a','-tzip','-mx=3',$archive,'.\*')} finally {Pop-Location}
 if((Get-Item $archive).Length -gt 1750MB){throw 'Bundle exceeds verified private Actions artifact capacity; no upload or partial product'}
 (Get-FileHash $archive).Hash | Set-Content $manifest -Encoding ASCII
} finally {Pop-Location}
