# SPDX-License-Identifier: GPL-3.0-or-later
# Read bounded visible labels only from the packaged CI process. No clicks, keys or registration.
param([Parameter(Mandatory)][ValidateRange(1,2147483647)][int]$TargetProcessId)
$ErrorActionPreference='Stop'
if($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or $env:RUNNER_OS -ne 'Windows' -or $env:GITHUB_REPOSITORY -ine 'Omnicode786/alam-cad-windows-build'){throw 'Hosted ALAM CAD smoke only'}
$expectedBin=[IO.Path]::GetFullPath((Join-Path $env:GITHUB_WORKSPACE 'unpacked\bin'))
$process=Get-Process -Id $TargetProcessId -ErrorAction Stop
$image=[IO.Path]::GetFullPath($process.MainModule.FileName)
if([IO.Path]::GetDirectoryName($image) -ine $expectedBin -or [IO.Path]::GetFileName($image) -notin @('kicad.exe','pcbnew.exe','eeschema.exe')){throw 'Not the unpacked smoke executable'}
$budget=28
$seen=New-Object 'System.Collections.Generic.HashSet[string]'
function Safe-Label([string]$raw){
  # Drop rooted paths, email or URL addresses, credentials and multi-line formatting before logs.
  $s=($raw -replace '[\r\n\t\x00-\x1f]+',' ').Trim()
  $s=$s -replace '(?i)\b(?:https?|file)://\S+','[url]'
  $s=$s -replace '(?i)\b[^\s@]+@[^\s@]+\.[^\s@]+','[email]'
  $s=$s -replace '(?i)\b(?:bearer\s+|(?:token|authorization|password|secret)\s*[:=]\s*)\S+','[redacted]'
  $s=$s -replace '(?i)(?:[A-Z]:[\\/]|\\\\|/)[^''"<>;\r\n]*','[path]'
  if($s.Length -gt 160){$s=$s.Substring(0,160)}
  return $s
}
# Run before UIA: a provider may hang and be killed by the parent before returning any text.
# Query only visible STATIC text controls under this PID's visible top-level dialog. Never read
# editable controls, failed-process dumps, accessibility values, or another process's text.
Add-Type -TypeDefinition @"
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
public static class AlamSmokeDialog {
  private delegate bool EnumCb(IntPtr win, IntPtr arg);
  [DllImport("user32.dll")] private static extern bool EnumWindows(EnumCb cb,IntPtr arg);
  [DllImport("user32.dll")] private static extern bool EnumChildWindows(IntPtr parent,EnumCb cb,IntPtr arg);
  [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr w,out uint pid);
  [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr w);
  [DllImport("user32.dll")] private static extern IntPtr GetWindow(IntPtr w,uint command);
  [DllImport("user32.dll",CharSet=CharSet.Unicode)] private static extern int GetClassName(IntPtr w,StringBuilder name,int cap);
  [DllImport("user32.dll",EntryPoint="GetWindowLongW")] private static extern int GetWindowStyle(IntPtr h,int field);
  [DllImport("user32.dll",EntryPoint="SendMessageTimeoutW",CharSet=CharSet.Unicode)]
  private static extern IntPtr GetLabel(IntPtr h,uint msg,UIntPtr limit,[Out] StringBuilder data,uint flags,uint timeout,out UIntPtr count);
  private static bool OwnVisible(IntPtr w,uint target){uint p;return GetWindowThreadProcessId(w,out p)!=0 && p==target && IsWindowVisible(w);}
  private static string ClassOf(IntPtr w){var n=new StringBuilder(80);return GetClassName(w,n,n.Capacity)>0?n.ToString():"";}
  public static string[] Read(int processId){
    uint target=(uint)processId;var results=new List<string>();var timer=Stopwatch.StartNew();int dialogs=0;
    EnumWindows(delegate(IntPtr w,IntPtr unused){
      if(timer.ElapsedMilliseconds>=1200 || dialogs>=6 || results.Count>=10)return false;
      if(!OwnVisible(w,target))return true;var cls=ClassOf(w);
      // wxWidgets can register a modal dialog as wxWindowNR rather than wxDialog.
      // In that case require an owned WS_POPUP, never the main editor frame.
      bool wxOwnedPopup=(cls=="wxWindowNR" || cls=="wxWindow") &&
          (GetWindowStyle(w,-16)&unchecked((int)0x80000000))!=0 && OwnVisible(GetWindow(w,4),target);
      if(cls!="#32770" && !cls.StartsWith("wxDialog",StringComparison.OrdinalIgnoreCase) && !wxOwnedPopup)return true;
      dialogs++;int visited=0;
      EnumChildWindows(w,delegate(IntPtr c,IntPtr ignore){
        if(++visited>96 || timer.ElapsedMilliseconds>=1200 || results.Count>=10)return false;
        if(!OwnVisible(c,target) || !String.Equals(ClassOf(c),"Static",StringComparison.OrdinalIgnoreCase))return true;
        int style=GetWindowStyle(c,-16)&31;
        if(style!=0 && style!=1 && style!=2 && style!=11 && style!=12)return true;
        var b=new StringBuilder(320);UIntPtr n;
        if(GetLabel(c,0x000D,(UIntPtr)320u,b,0x23,60,out n)!=IntPtr.Zero && n.ToUInt64()>0 && n.ToUInt64()<320)
          results.Add(b.ToString());
        return true;},IntPtr.Zero);
      return true;},IntPtr.Zero);
    return results.ToArray();
  }
}
"@
foreach($label in [AlamSmokeDialog]::Read($TargetProcessId)){
  $s=Safe-Label $label
  if($s -and $seen.Add($s)){Write-Output "Win32.Static $s";$budget--}
}
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$cond=New-Object Windows.Automation.PropertyCondition([Windows.Automation.AutomationElement]::ProcessIdProperty,$TargetProcessId)
$windows=[Windows.Automation.AutomationElement]::RootElement.FindAll([Windows.Automation.TreeScope]::Children,$cond)
$walker=[Windows.Automation.TreeWalker]::ControlViewWalker
$timer=[Diagnostics.Stopwatch]::StartNew()
for($i=0;$i -lt [Math]::Min(6,$windows.Count) -and $budget -gt 0;$i++){
  $q=New-Object 'System.Collections.Generic.Queue[object]'
  $q.Enqueue($windows[$i])
  while($q.Count -gt 0 -and $budget -gt 0 -and $timer.ElapsedMilliseconds -lt 5000){
    $item=$q.Dequeue()
    try {
      $info=$item.Current
      if($info.ProcessId -ne $TargetProcessId){continue}
      $kind=$info.ControlType.ProgrammaticName
      if(!$info.IsOffscreen -and $kind -in @('ControlType.Window','ControlType.Text','ControlType.Button')){
        $s=Safe-Label ([string]$info.Name)
        if($s -and $seen.Add($s)){Write-Output "$kind $s";$budget--}
      }
      $kid=$walker.GetFirstChild($item);$n=0
      while($kid -and $n -lt 24 -and $q.Count -lt 28){$q.Enqueue($kid);$kid=$walker.GetNextSibling($kid);$n++}
    }catch{}
  }
}
