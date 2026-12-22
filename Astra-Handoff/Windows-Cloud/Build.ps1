# Run only inside the approved private, ephemeral Windows CI job, never on a workstation.
param([ValidateSet('Build','Smoke')][string]$Mode='Build')
$ErrorActionPreference='Stop'
if ($env:GITLAB_CI -ne 'true' -or $env:CI_PROJECT_VISIBILITY -ne 'private' -or $env:CI_PIPELINE_SOURCE -ne 'web') { throw 'Private manual GitLab CI only' }
if ($env:ALAM_INCLUDED_ONLY -ne 'verified' -or $env:ALAM_SOURCE_APPROVED -ne 'yes') { throw 'Verify quota, privacy and source approval first' }
if ([int]$env:ALAM_FREE_MINUTES -lt 200 -or [int]$env:ALAM_ARTIFACT_LIMIT_MIB -lt 1) { throw 'Account quota or artifact limit not confirmed' }
$root=(Resolve-Path -LiteralPath $env:CI_PROJECT_DIR).Path
$here=$PSScriptRoot
$up='1f667ac525d6b29f66e28f75daefec7ee619c571'
$checkpoint='8ddc580779a8f4aff21e9ec099c4a60d6b760bf5'
$builderVersion='f8a086c150f104b1332c3c4b766fe18863371ddf'
$vcpkgVersion='0e5eb43501dab17aa055dd54bd7a8c018f330fe2'
$overlayHash='388AEEB46FFC9E88C71ABF8AFE5F9098298109EFCB2F482BCD6593F63BD863E2'
function Run([string]$Program,[string[]]$Arguments){ & $Program @Arguments; if ($LASTEXITCODE -ne 0){throw "$Program failed with $LASTEXITCODE"} }
function Space([int]$n){$v=(Get-Item -LiteralPath $root).PSDrive.Free; if($v -lt [int64]$n*1GB){throw "Requires $n GiB free on workspace; found $([math]::Round($v/1GB,1))."}}
function Checkout([string]$url,[string]$rev,[string]$dir){
 Run git @('init','--quiet',$dir)
 Run git @('-C',$dir,'-c','gc.auto=0','fetch','--quiet','--no-tags','--depth=1',$url,$rev)
 Run git @('-C',$dir,'-c','core.autocrlf=false','-c','core.longpaths=true','checkout','--quiet','--detach','FETCH_HEAD')
 if ((git -C $dir rev-parse HEAD).Trim() -ne $rev){throw 'Pinned source mismatch'}
}
function MustExist([string]$base,[string[]]$paths){foreach($p in $paths){if(!(Test-Path -LiteralPath (Join-Path $base $p))){throw "Missing package member: $p"}}}
$release=Join-Path $root 'delivery'
$archive=Join-Path $release 'ALAM-CAD-Windows-x64.zip'
$manifest=Join-Path $release 'SHA256.txt'
if ($Mode -eq 'Smoke') {
 if((Get-FileHash -LiteralPath $archive).Hash -ne (Get-Content -LiteralPath $manifest -Raw).Trim()){throw 'Archive checksum mismatch'}
 $test=Join-Path $root 'unpacked'
 if(Test-Path -LiteralPath $test){throw 'Fresh smoke directory required'}
 Run 7z @('x',$archive,"-o$test",'-y')
 MustExist $test @('bin/kicad.exe','bin/kicad-cli.exe','bin/eeschema.exe','bin/pcbnew.exe','bin/gerbview.exe','bin/_eeschema.dll','bin/_pcbnew.dll','share/kicad/symbols','share/kicad/footprints','share/kicad/template','mcp-python/python.exe','alam-cad/mcp_stdio/server.py','BUILD-IDENTITY.json','COPYRIGHT.txt')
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
 foreach($f in @('mcp_stdio/test_stdio.py','mcp_stdio/test_native_stdio.py')){Run $py @('-I','-B',"$test/alam-cad/$f")}
 # Launch only the new package, observe its own top-level visible window, never a process from the user's PC.
 $proc=Start-Process -FilePath "$test/bin/kicad.exe" -WorkingDirectory $test -PassThru
 try {
   $seen=$false
   for($i=0;$i -lt 45;$i++){ Start-Sleep -Seconds 1; $proc.Refresh(); if($proc.HasExited){throw "Manager exited during startup: $($proc.ExitCode)"}; if($proc.MainWindowHandle -ne 0 -and $proc.MainWindowTitle -match 'ALAM CAD'){ $seen=$true;break} }
   if(!$seen){throw 'Branded GUI window not verified; interactive clean Windows test required'}
 } finally {if(!$proc.HasExited){$proc.Kill();$proc.WaitForExit()};$proc.Dispose()}
 'CLEAN PACKAGE SMOKE PASSED'; return
}
$parentPid = (Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $PID").ParentProcessId
if(!$parentPid -or $env:ALAM_BOUNDED_WORKER -ne "child:$parentPid"){throw 'Use guarded build'}
$job=Join-Path $root 'w'
if(Test-Path -LiteralPath $job){throw 'New runner workspace required'}
New-Item -ItemType Directory $job | Out-Null
$builder=Join-Path $job 'wb'; $src=Join-Path $builder '.build/kicad'
$vcpkg=Join-Path $job 'v'; $build=Join-Path $src 'build/x64-windows-Release'
$stage=Join-Path $builder '.out/x64-windows-Release'
Checkout 'https://gitlab.com/kicad/packaging/kicad-win-builder.git' $builderVersion $builder
Checkout 'https://github.com/microsoft/vcpkg.git' $vcpkgVersion $vcpkg
Checkout 'https://gitlab.com/kicad/code/kicad.git' $up $src
$overlay=Join-Path $here 'source-overlay.zip'
if((Get-FileHash -LiteralPath $overlay).Hash -ne $overlayHash){throw 'Overlay checksum mismatch'}
Expand-Archive -LiteralPath $overlay -DestinationPath $src -Force
Run git @('-C',$src,'add','--','alam-cad','include/alam_cad_branding.h','common/startwizard/startwizard.cpp','kicad/kicad.cpp','kicad/kicad_manager_frame.cpp')
Run git @('-C',$src,'-c','user.name=ALAM CAD Build','-c','user.email=build@localhost','-c','commit.gpgsign=false','commit','-qm',"Build input from ALAM CAD $checkpoint")
$sourceCommit=(git -C $src rev-parse HEAD).Trim()
$env:VCPKG_DISABLE_METRICS='1'
$env:VCPKG_BINARY_SOURCES='clear;nuget,https://gitlab.com/api/v4/projects/27426693/packages/nuget/index.json,read'
$env:CMAKE_BUILD_PARALLEL_LEVEL='2'
Push-Location $builder
try {
 Run "$vcpkg/bootstrap-vcpkg.bat" @('-disableMetrics')
 # Environment setup only, never run the stock -Build (it would replace the fork checkout).
 Run powershell.exe @('-NoProfile','-File',"$builder/build.ps1",'-Config','-VcpkgPath',$vcpkg)
 & "$builder/build.ps1" -Env -Arch x64
 if($LASTEXITCODE -ne 0){throw 'Builder environment initialization failed'}
 $cfg="$builder/build.ps1"
 # Keep packaging stable on a shallow checkout: do not let nightly lookup use a missing tag.
 $pcfg=Get-Content "$builder/build-configs/kicad-nightly.json" -Raw | ConvertFrom-Json
 $pcfg.train='stable'
 $pcfg.package_version='11.0.0-rc1-alam'
 $pcfg.custom_python=$false
 $pcfg | ConvertTo-Json -Depth 12 | Set-Content "$builder/build-configs/alam-native.json" -Encoding UTF8
 $env:VCPKG_ROOT=$vcpkg
 Run cmake @('-S',$src,'-B',$build,'-G','Ninja','-DCMAKE_BUILD_TYPE=Release',"-DCMAKE_INSTALL_PREFIX=$stage","-DCMAKE_TOOLCHAIN_FILE=$vcpkg/scripts/buildsystems/vcpkg.cmake","-DVCPKG_OVERLAY_TRIPLETS=$src/tools/custom_vcpkg_triplets",'-DVCPKG_TARGET_TRIPLET=x64-windows','-DVCPKG_HOST_TRIPLET=x64-windows','-DVCPKG_INSTALL_OPTIONS=--only-binarycaching;--x-abi-tools-use-exact-versions','-DKICAD_BUILD_QA_TESTS=OFF','-DKICAD_BUILD_I18N=ON','-DKICAD_IPC_API=ON','-DKICAD_USE_OCC=ON')
 Space 12
 Run cmake @('--build',$build,'--parallel','2')
 Space 7
 # Packaging stage collects the release binaries, runtime DLLs, simulation support and locale data.
 Run powershell.exe @('-NoProfile','-File',$cfg,'-PreparePackage','-Arch','x64','-BuildConfigName','alam-native','-Lite')
 MustExist $stage @('bin/kicad.exe','bin/kicad-cli.exe','bin/eeschema.exe','bin/pcbnew.exe')
 # Include redistributable CRT DLLs app-local; never install VC runtime on the user's PC.
 $crt=Get-ChildItem (Join-Path $env:VCToolsRedistDir 'x64') -Directory -Filter 'Microsoft.VC*.CRT' | Select-Object -First 1
 if(!$crt){throw 'VC++ redistributable DLL set missing'}
 Get-ChildItem -LiteralPath $crt.FullName -File -Filter '*.dll' | Copy-Item -Destination "$stage/bin"
 $env:PATH="$stage/bin;$env:PATH"
 $libs=[ordered]@{'kicad-symbols'='63659d9742145fe38f5a04081971d3ca3944c313';'kicad-footprints'='eccfd9e53926f0d28096f0b80a9e49ecb21f19f5';'kicad-templates'='3ed4538b0f965d821df63a5fffc4441e723cfe7f'}
 foreach($l in $libs.Keys){
   $lib=Join-Path $job $l; Checkout "https://gitlab.com/kicad/libraries/$l.git" $libs[$l] $lib
   Run cmake @('-S',$lib,'-B',"$lib/b",'-G','Ninja',"-DCMAKE_INSTALL_PREFIX=$stage",'-DKICAD_PACK_SYM_LIBRARIES=ON')
   Run cmake @('--build',"$lib/b",'--parallel','2')
   Run cmake @('--install',"$lib/b")
   $lic=Get-ChildItem $lib -File | Where-Object Name -Match '^(LICENSE|COPYING)' 
   if(!$lic){throw "Library license not found: $l"}
   $to=New-Item -ItemType Directory -Force "$stage/licenses/$l"; $lic | Copy-Item -Destination $to.FullName
 }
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
 Run $py @('-I','-m','ensurepip','--default-pip')
 Run $py @('-I','-m','pip','--isolated','install','--index-url','https://pypi.org/simple','--only-binary=:all:','--require-hashes','--no-cache-dir','-r',"$stage/alam-cad/mcp_stdio/requirements-win-py312.lock")
 $identity=@{checkpoint=$checkpoint;upstream=$up;overlay=$overlayHash;source_commit=$sourceCommit;builder=$builderVersion;vcpkg=$vcpkgVersion;libraries=$libs;host='Windows x64';package='Portable release candidate; no code signing. Optional 3D model library not included.'}
 $identity | ConvertTo-Json -Depth 4 | Set-Content "$stage/BUILD-IDENTITY.json" -Encoding UTF8
 @('ALAM CAD Windows x64: extract the whole ZIP, then run bin\kicad.exe.','The application is unsigned. Optional full 3D model libraries are not included.','Local read-only MCP: run mcp-python\python.exe -I -B alam-cad\mcp_stdio\server.py.','See alam-cad\mcp_stdio\README.md to allowlist saved designs. No live editor write support.') | Set-Content "$stage/START-HERE.txt" -Encoding UTF8
 Space 3
 New-Item -ItemType Directory -Path $release | Out-Null
 Push-Location $stage
 try {Run 7z @('a','-tzip','-mx=3',$archive,'.\*')} finally {Pop-Location}
 if((Get-Item $archive).Length -gt ([int64]$env:ALAM_ARTIFACT_LIMIT_MIB * 1MB * 0.95)){throw 'Bundle exceeds verified GitLab job artifact cap (including safety margin); no upload'}
 (Get-FileHash $archive).Hash | Set-Content $manifest -Encoding ASCII
} finally {Pop-Location}

