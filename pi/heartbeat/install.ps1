# Registers (or updates) the "Glance Heartbeat" scheduled task for the current user. No elevation needed.
# Triggers: every minute while logged on, plus 3 s after unlocking so the dashboard wakes right away.
# Leave out -PiHost if you only have the Android app.
#   .\install.ps1 -PiHost pi@raspberrypi.local [-PiIp 192.168.1.50] [-IdleMinutes 15]
# Remove: Unregister-ScheduledTask -TaskName 'Glance Heartbeat' -Confirm:$false
param(
    [string]$PiHost = '',
    [string]$PiIp = '',
    [string]$File = '/tmp/desk-heartbeat',
    [int]$IdleMinutes = 15
)
$name = 'Glance Heartbeat'
$user = "$env:USERDOMAIN\$env:USERNAME"
$script = Join-Path $PSScriptRoot 'desk-heartbeat.ps1'

$params = "-File `"$File`" -IdleMinutes $IdleMinutes"
if ($PiHost) { $params += " -PiHost `"$PiHost`"" }
if ($PiIp) { $params += " -PiIp `"$PiIp`"" }

# conhost --headless keeps a console window from flashing up every minute.
$action = New-ScheduledTaskAction -Execute "$env:WINDIR\System32\conhost.exe" `
    -Argument "--headless powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$script`" $params"

$every = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 1)
$cls = Get-CimClass -Namespace Root/Microsoft/Windows/TaskScheduler -ClassName MSFT_TaskSessionStateChangeTrigger
$unlock = New-CimInstance -CimClass $cls -ClientOnly -Property @{ StateChange = 8; UserId = $user; Delay = 'PT3S' }

$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -Hidden `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Seconds 50)

Register-ScheduledTask -TaskName $name -Action $action -Trigger @($every, $unlock) -Principal $principal `
    -Settings $settings -Force `
    -Description "Tells Glance (the Pi over ssh, the phone by broadcast) that this PC is in use. Source: $PSScriptRoot" |
    Out-Null
Get-ScheduledTask -TaskName $name | Select-Object TaskName, State
