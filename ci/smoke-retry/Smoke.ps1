# SPDX-License-Identifier: GPL-3.0-or-later
# A regression-only derivative of the tested ci/Native.ps1 at 995ec815; never builds or uploads.
$ErrorActionPreference='Stop'
$evt=Get-Content -Raw -LiteralPath $env:GITHUB_EVENT_PATH|ConvertFrom-Json
if ($env:GITHUB_EVENT_NAME -cne 'workflow_dispatch' -or $env:GITHUB_ACTOR -cne 'Omnicode786' -or $env:GITHUB_TRIGGERING_ACTOR -cne 'Omnicode786' -or $env:GITHUB_REPOSITORY -ine 'Omnicode786/alam-cad-windows-build' -or $env:GITHUB_REF -cne 'refs/heads/main' -or $evt.repository.id -ne 1506679932 -or $evt.repository.private -ne $false -or $evt.inputs.confirm_standard_public -notin @($true,'true') -or $env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or $env:RUNNER_OS -cne 'Windows' -or $env:RUNNER_ARCH -cne 'X64' -or $env:ImageOS -cne 'win22'){throw 'Expected a public, owner-triggered, standard hosted Windows retry'}
$work=Join-Path $env:RUNNER_TEMP 'alam-50994183715-smoke'
if(Test-Path -LiteralPath $work){ throw 'Fresh scratch directory required' }
$null=New-Item -ItemType Directory -Path $work
$zip=Join-Path $env:RUNNER_TEMP 'alam-retry-delivery/ALAM-CAD-Windows-x64.zip'
if((Get-FileHash -LiteralPath $zip).Hash -ine 'e43ee347992c2247615a2a18b928a4f3a22068f719f66fe8526b317de5283aac'){throw 'Wrong inner package SHA-256'}
function Run([string]$Exe,[string[]]$Arguments){& $Exe @Arguments; if($LASTEXITCODE -ne 0){throw "Failed: $([IO.Path]::GetFileName($Exe)) ($LASTEXITCODE)"}}
$test=Join-Path $work 'unpacked'
$seven=(Get-Command 7z.exe -CommandType Application -ErrorAction Stop).Source
Run $seven @('x',$zip,"-o$test",'-y','-bso0','-bsp0')
$req=@('bin/kicad.exe','bin/kicad-cli.exe','bin/eeschema.exe','bin/pcbnew.exe','bin/gerbview.exe','bin/_eeschema.dll','bin/_pcbnew.dll','share/kicad/symbols','share/kicad/footprints','share/kicad/template','mcp-python/python.exe','alam-cad/mcp_stdio/server.py','BUILD-IDENTITY.json','CAPABILITY-REGISTER.json','alam-cad/project_memory/journal.py','alam-cad/editing/silk_move.h','COPYRIGHT.txt','lib/ngspice','share/kicad/internat')
foreach($leaf in $req){if(!(Test-Path -LiteralPath (Join-Path $test $leaf))){throw "Package missing $leaf"}}
$id=Get-Content "$test/BUILD-IDENTITY.json" -Raw|ConvertFrom-Json
if($id.checkpoint -ne 'e32e91311edddf724db754602f2acd6a40c5ce9d' -or $id.source_commit -ne 'e2f767c7c01ece07be7eb33cb61f22aa1042bf2a' -or $id.upstream -ne '1f667ac525d6b29f66e28f75daefec7ee619c571' -or $id.overlay -ine 'ECDF3D589A1EC085C4DFB15F244702BFE99A8215B17A324806FCE08C24C26CB1'){throw 'Package identity mismatch'}
$env:PYTHONPATH=$null;$env:PYTHONHOME=$null
$env:ALAM_NATIVE_KICAD_CLI=Join-Path $test 'bin/kicad-cli.exe'
if((Get-FileHash $env:ALAM_NATIVE_KICAD_CLI).Hash -ine '6b90567c8fff38cb478b3d25da12799e18c2afbf5ff2d57a6b0a6b9b861ec3ed'){throw 'Unexpected native CLI'}
$env:KICAD_CONFIG_HOME=Join-Path $work 'cli-settings'
$env:PATH="$env:SystemRoot\system32;$env:SystemRoot"
$v=(& $env:ALAM_NATIVE_KICAD_CLI version --format commit|Out-String).Trim()
if($LASTEXITCODE -ne 0 -or $v -notmatch [regex]::Escape($id.source_commit.Substring(0,10))){throw 'Native loader or runtime version mismatch'}
$py=Join-Path $test 'mcp-python/python.exe'
foreach($entry in @(@('mcp_stdio/test_stdio.py',7),@('mcp_stdio/test_native_stdio.py',1),@('project_memory/test_journal.py',16),@('project_memory/test_memory_stdio.py',3))){
  $out=& $py '-I' '-B' "$test/alam-cad/$($entry[0])" 2>&1
  $ret=$LASTEXITCODE
  $txt=$out|Out-String
  if($ret -ne 0 -or $txt -notmatch ('Ran '+$entry[1]+' tests? in ') -or $txt -notmatch '(?m)^OK\s*$' -or $txt -match '(?m)^OK \(skipped='){throw "Failed/skipped or wrong test count: $($entry[0]); native exit $ret"}
  Write-Host "Passed $($entry[1]) in $($entry[0])"
}
foreach($spec in @(@('sym-lib-table','SYMBOL_DIR','symbols','Device.kicad_sym',223),@('fp-lib-table','FOOTPRINT_DIR','footprints','Resistor_SMD.pretty',155))){
  $table=[IO.File]::ReadAllText("$test/share/kicad/template/$($spec[0])");$prefix='$'+'{KICAD11_'+$spec[1]+'}/'
  $hits=[regex]::Matches($table,'\(uri\s+"([^"]+)"\)')
  if($hits.Count -ne $spec[4] -or !$table.Contains($prefix+$spec[3])){throw "Unexpected packaged table $($spec[0])"}
  foreach($hit in $hits){$uri=$hit.Groups[1].Value;if(!$uri.StartsWith($prefix)){throw 'Unexpected library table URI'};$leaf=$uri.Substring($prefix.Length)
    if(!$leaf -or $leaf -match '[/\\:]|\.\.' -or !(Test-Path -LiteralPath "$test/share/kicad/$($spec[2])/$leaf")){throw 'Unresolved installed library file'}
  }
  Write-Host "Validated $($hits.Count) bundled URIs in $($spec[0])"
}
# Fresh profile only. Force the native Cairo backend on this GPU-unqualified hosted worker.
$env:KICAD_SOFTWARE_RENDERING='1'
$env:TEMP=Join-Path $work 'gui-temp';$env:TMP=$env:TEMP
$null=New-Item -Type Directory -Path $env:TEMP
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
  $out=Join-Path $work "diagnostic-$procId.log"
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
$failures=@()
$env:KICAD_CONFIG_HOME=Join-Path $work 'fresh-ui-settings'
try{Observe 'kicad.exe' @() '^ALAM CAD Setup$' 'Fresh wizard'}catch{$failures+=@($_.Exception.Message)}
$fixture=Join-Path $work 'gui-fixture';$null=New-Item -ItemType Directory -Path $fixture
Get-ChildItem -LiteralPath "$test/qa/data/cli/basic_test" -File|Copy-Item -Destination $fixture
$orig=@{};Get-ChildItem -LiteralPath $fixture -File|ForEach-Object {$orig[$_.Name]=(Get-FileHash -LiteralPath $_.FullName).Hash}
# A distinct fresh but seeded profile per editor avoids reusing UI state/locks left by an earlier process.
foreach($g in @(@('kicad.exe','','^ALAM CAD(?: 11\.0)?$','Seeded manager'),@('pcbnew.exe','basic_test.kicad_pcb','basic_test.*PCB Editor','PCB fixture editor'),@('eeschema.exe','basic_test.kicad_sch','basic_test.*Schematic Editor','Schematic fixture editor'))){
  $env:KICAD_CONFIG_HOME=Join-Path $work ("seed-"+$g[0]);$cfg=Join-Path $env:KICAD_CONFIG_HOME '11.0';$null=New-Item -ItemType Directory -Path $cfg -Force
  [IO.File]::WriteAllText("$cfg/kicad_common.json",'{"do_not_show_again":{"data_collection_prompt":true,"update_check_prompt":true}}')
  [IO.File]::WriteAllText("$cfg/kicad.json",'{"system":{"check_for_kicad_updates":false},"pcm":{"check_for_updates":false}}')
  foreach($n in @('sym-lib-table','fp-lib-table')){Copy-Item -LiteralPath "$test/share/kicad/template/$n" -Destination "$cfg/$n"}
  [IO.File]::WriteAllText("$cfg/design-block-lib-table",'(design_block_lib_table (version 7))')
  $fileArgs=@();if($g[1]){$fileArgs+=('"{0}"' -f (Join-Path $fixture $g[1]))}
  try{Observe $g[0] $fileArgs $g[2] $g[3]}catch{$failures+=@($_.Exception.Message)}
}
foreach($n in $orig.Keys){if((Get-FileHash -LiteralPath (Join-Path $fixture $n)).Hash -ne $orig[$n]){$failures+=@("Fixture changed: $n")}}
if($failures.Count){foreach($failure in $failures){Write-Host ("FAIL: "+$failure)};throw 'Windows smoke did not pass all gates'}
'PASS: actual Windows setup, manager, PCB editor, schematic editor, CLI, MCP, journals, libraries. Software rendering only.'
