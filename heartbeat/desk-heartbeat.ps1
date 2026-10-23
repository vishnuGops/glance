# Tells Glance that someone is at this Windows PC. Run every minute (and on unlock) by the
# "Glance Heartbeat" scheduled task, see install.ps1. While the session is unlocked and the last
# keyboard/mouse input is under $IdleMinutes old, it touches the heartbeat file on the Pi over ssh.
# Glance shows its away screen once that file goes stale, so sleep, shutdown and crashes
# all fail safe to "away".
param(
    [Parameter(Mandatory)][string]$PiHost,   # ssh destination: a Host from ~/.ssh/config, or user@host
    [string]$PiIp = '',                      # optional IP, used instead of the name (mDNS is flaky on Windows)
    [string]$File = '/tmp/desk-heartbeat',   # must match [presence] heartbeat_file in config.toml
    [int]$IdleMinutes = 15
)

# LogonUI runs while the session is locked; input on the lock screen doesn't count.
if (Get-Process LogonUI -ErrorAction SilentlyContinue) { exit 0 }

Add-Type -Namespace Glance -Name Input -MemberDefinition @'
[StructLayout(LayoutKind.Sequential)]
public struct LASTINPUTINFO { public uint cbSize; public uint dwTime; }
[DllImport("user32.dll")] static extern bool GetLastInputInfo(ref LASTINPUTINFO info);
public static uint IdleMs() {
    var info = new LASTINPUTINFO();
    info.cbSize = (uint)Marshal.SizeOf(info);
    GetLastInputInfo(ref info);
    return unchecked((uint)Environment.TickCount - info.dwTime);
}
'@

if ([Glance.Input]::IdleMs() -ge $IdleMinutes * 60000) { exit 0 }

$opts = @('-o', 'BatchMode=yes', '-o', 'ConnectTimeout=5')
if ($PiIp) { $opts += @('-o', "HostName=$PiIp") }
& "$env:WINDIR\System32\OpenSSH\ssh.exe" @opts $PiHost "touch $File"
exit $LASTEXITCODE
