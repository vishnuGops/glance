# Tells Glance that someone is at this Windows PC. Run every minute (and on unlock) by the
# "Glance Heartbeat" scheduled task, see install.ps1. While the session is unlocked, it
#   - broadcasts "glance idle=SECONDS" on the local network for the Android app, which applies its own limit;
#   - touches the heartbeat file on the Pi over ssh if the last input is under $IdleMinutes old.
# Both show their away screen once this stops, so sleep, shutdown and crashes all fail safe to "away".
param(
    [string]$PiHost = '',                    # ssh destination: a Host from ~/.ssh/config, or user@host. Empty: no Pi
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

$idleMs = [Glance.Input]::IdleMs()

# To each network's own broadcast address: 255.255.255.255 would only reach one adapter, often a virtual one.
$message = [Text.Encoding]::ASCII.GetBytes("glance idle=$([math]::Floor($idleMs / 1000))")
$udp = New-Object Net.Sockets.UdpClient
$udp.EnableBroadcast = $true
foreach ($nic in [Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces()) {
    $ip = $nic.GetIPProperties()
    if ($nic.OperationalStatus -ne 'Up' -or -not $ip.GatewayAddresses.Count) { continue }
    foreach ($a in $ip.UnicastAddresses | Where-Object { $_.Address.AddressFamily -eq 'InterNetwork' }) {
        $addr = $a.Address.GetAddressBytes(); $mask = $a.IPv4Mask.GetAddressBytes()
        $to = [Net.IPAddress]::new([byte[]](0..3 | ForEach-Object { $addr[$_] -bor (255 - $mask[$_]) }))
        try { [void]$udp.Send($message, $message.Length, [Net.IPEndPoint]::new($to, 45823)) } catch { }  # Presence.kt
    }
}
$udp.Close()

if (-not $PiHost -or $idleMs -ge $IdleMinutes * 60000) { exit 0 }

$opts = @('-o', 'BatchMode=yes', '-o', 'ConnectTimeout=5')
if ($PiIp) { $opts += @('-o', "HostName=$PiIp") }
& "$env:WINDIR\System32\OpenSSH\ssh.exe" @opts $PiHost "touch $File"
exit $LASTEXITCODE
