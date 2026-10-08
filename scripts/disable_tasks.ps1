$ErrorActionPreference = "Stop"
Disable-ScheduledTask -TaskName "daily-brief-morning" | Out-Null
Disable-ScheduledTask -TaskName "daily-brief-evening" | Out-Null
Write-Output "disabled daily-brief-morning and daily-brief-evening"
