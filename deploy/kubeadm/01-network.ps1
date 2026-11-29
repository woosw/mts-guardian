# Hyper-V 내부 스위치 + NAT (관리자 PowerShell에서 실행)
#   powershell -ExecutionPolicy Bypass -File C:\finllm\mts-guardian\deploy\kubeadm\01-network.ps1
# 여러 번 실행해도 안전하다 (이미 있으면 건너뜀).
$ErrorActionPreference = "Stop"
$SwitchName = "k8s-internal"
$Gateway    = "10.10.0.1"
$Prefix     = 24
$NatName    = "k8s-nat"
$NatRange   = "10.10.0.0/24"

if (-not (Get-VMSwitch -Name $SwitchName -ErrorAction SilentlyContinue)) {
    New-VMSwitch -Name $SwitchName -SwitchType Internal | Out-Null
    Write-Host "스위치 생성: $SwitchName"
} else { Write-Host "스위치 있음: $SwitchName" }

$ifIndex = (Get-NetAdapter -Name "vEthernet ($SwitchName)").ifIndex
if (-not (Get-NetIPAddress -InterfaceIndex $ifIndex -IPAddress $Gateway -ErrorAction SilentlyContinue)) {
    New-NetIPAddress -IPAddress $Gateway -PrefixLength $Prefix -InterfaceIndex $ifIndex | Out-Null
    Write-Host "게이트웨이 IP: $Gateway/$Prefix"
} else { Write-Host "게이트웨이 IP 있음" }

if (-not (Get-NetNat -Name $NatName -ErrorAction SilentlyContinue)) {
    $clash = Get-NetNat -ErrorAction SilentlyContinue | Where-Object { $_.InternalIPInterfaceAddressPrefix -eq $NatRange }
    if ($clash) { throw "같은 대역의 NAT가 이미 있음: $($clash.Name)" }
    New-NetNat -Name $NatName -InternalIPInterfaceAddressPrefix $NatRange | Out-Null
    Write-Host "NAT 생성: $NatName ($NatRange)"
} else { Write-Host "NAT 있음: $NatName" }

# WSL(별도 가상 네트워크)에서 VM으로 SSH가 닿도록 두 어댑터 사이 전달을 켠다.
# (Windows에서는 VM에 닿아도 WSL에서는 안 닿는 문제, 2026-11-29)
Get-NetIPInterface -AddressFamily IPv4 |
    Where-Object { $_.InterfaceAlias -match 'WSL|k8s-internal' } |
    Set-NetIPInterface -Forwarding Enabled
Get-NetIPInterface -AddressFamily IPv4 |
    Where-Object { $_.InterfaceAlias -match 'WSL|k8s-internal' } |
    Select-Object InterfaceAlias, Forwarding

Get-VMSwitch -Name $SwitchName | Select-Object Name, SwitchType
Get-NetNat -Name $NatName | Select-Object Name, InternalIPInterfaceAddressPrefix
