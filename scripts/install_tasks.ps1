$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$py = (Get-Command py -ErrorAction Stop).Source

function Register-BriefTask([string]$Name, [string]$Edition, [string]$At) {
    $action = New-ScheduledTaskAction -Execute $py -Argument "-3 `"$root\brief.py`" $Edition" -WorkingDirectory $root
    $trigger = New-ScheduledTaskTrigger -Daily -At $At
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 50) -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName $Name -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
    Write-Output "registered $Name at $At"
}

Register-BriefTask "daily-brief-morning" "morning" "08:20"
Register-BriefTask "daily-brief-evening" "evening" "22:20"
Write-Output "tasks use local time. A failed run waits 15 minutes and tries once more."
