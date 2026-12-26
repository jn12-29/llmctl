<#
.SYNOPSIS
Manage the LAN forward to a loopback API independently of Tailscale Serve.
.DESCRIPTION
Run On to enable forwarding. Run Update after a DHCP address change.
Off removes the forward and its firewall rule, even when disconnected.
#>
param(
    [Parameter(Position = 0)]
    [ValidateSet('On', 'Off', 'Update', 'Status')]
    [string]$Action = 'Status',
    [Parameter(Mandatory)]
    [int]$Port,
    [Parameter(Mandatory)]
    [string]$InterfaceAlias,
    [Parameter(Mandatory)]
    [string]$RuleName
)

$ErrorActionPreference = 'Stop'
$netsh = Join-Path $env:SystemRoot 'System32\netsh.exe'
$rule = Get-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue
if ($rule) {
    $previous = ($rule | Get-NetFirewallAddressFilter).LocalAddress
}

if ($Action -eq 'Status') {
    & $netsh interface portproxy show v4tov4
    if (!$rule) { 'LAN firewall rule is absent.'; return }
    $rule | Select-Object Name, Enabled, Profile, @{Name='LocalAddress'; Expression={$previous}}
    return
}

$user = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
if (!$user.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'LAN changes require an administrator PowerShell.'
}

if ($Action -ne 'Off') {
    if ($Action -eq 'Update' -and !$rule) { 'LAN forwarding is off.'; return }
    $address = (Get-NetIPAddress -InterfaceAlias $InterfaceAlias -AddressFamily IPv4 -AddressState Preferred -SkipAsSource $false).IPAddress
    if (@($address).Count -ne 1) { throw 'Expected one preferred IPv4 address on the selected interface.' }
    if ($address -eq $previous) { "Already forwarding ${address}:$port"; return }
}

if ($rule) {
    & $netsh interface portproxy delete v4tov4 listenaddress=$previous listenport=$port
    if ($LASTEXITCODE) { throw "Failed to remove the forward on ${previous}:$port" }
    $rule | Remove-NetFirewallRule
}
if ($Action -eq 'Off') { 'LAN forwarding is off.'; return }

New-NetFirewallRule -Name $ruleName -DisplayName $ruleName -Direction Inbound -Action Allow -Profile Any -InterfaceAlias $InterfaceAlias -LocalAddress $address -RemoteAddress Any -Protocol TCP -LocalPort $port | Out-Null
& $netsh interface portproxy add v4tov4 listenaddress=$address listenport=$port connectaddress=127.0.0.1 connectport=$port
if ($LASTEXITCODE) {
    Remove-NetFirewallRule -Name $ruleName
    throw "Failed to forward ${address}:$port"
}
"Forwarding ${address}:$port to 127.0.0.1:$port"
