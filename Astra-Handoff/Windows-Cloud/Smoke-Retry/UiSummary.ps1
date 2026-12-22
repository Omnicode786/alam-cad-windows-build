# SPDX-License-Identifier: GPL-3.0-or-later
# Read names from this one hosted application only; no clicks, input, screenshots or clipboard.
param([Parameter(Mandatory)][int]$TargetProcessId)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$cond=New-Object Windows.Automation.PropertyCondition([Windows.Automation.AutomationElement]::ProcessIdProperty,$TargetProcessId)
$windows=[Windows.Automation.AutomationElement]::RootElement.FindAll([Windows.Automation.TreeScope]::Children,$cond)
$budget=28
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
      # Use names only from window, button and text roles. Never inspect values, other applications or hidden text fields.
      $kind=$info.ControlType.ProgrammaticName
      if(!$info.IsOffscreen -and $kind -in @('ControlType.Window','ControlType.Text','ControlType.Button')){
        $name=([string]$info.Name -replace '[\r\n\t]+',' ').Trim()
        $name=$name -replace '(?i)(?:[A-Z]:\\|/)(?:[^\s''"<>]+[/\\])*[^\s''"<>]*','[path]'
        if($name.Length -gt 160){$name=$name.Substring(0,160)}
        if($name){Write-Output "$kind $name";$budget--}
      }
      $kid=$walker.GetFirstChild($item);$n=0
      while($kid -and $n -lt 24 -and $q.Count -lt 28){$q.Enqueue($kid);$kid=$walker.GetNextSibling($kid);$n++}
    }catch{}
  }
}
