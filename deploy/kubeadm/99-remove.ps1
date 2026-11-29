# kubeadm VM·네트워크 전부 삭제 (관리자 PowerShell). 되돌릴 수 없음: 디스크 파일까지 지운다.
param([string]$VmRoot = "C:\HyperV\mts-k8s", [switch]$KeepNetwork)
$ErrorActionPreference = "Stop"
Get-VM | Where-Object { $_.Name -like "k8s-*" } | ForEach-Object {
    if ($_.State -ne "Off") { Stop-VM -Name $_.Name -TurnOff -Force }
    Remove-VM -Name $_.Name -Force
    Write-Host "VM 삭제: $($_.Name)"
}
if (Test-Path $VmRoot) { Remove-Item -Recurse -Force $VmRoot; Write-Host "디스크 삭제: $VmRoot" }
if (-not $KeepNetwork) {
    Remove-NetNat -Name "k8s-nat" -Confirm:$false -ErrorAction SilentlyContinue
    Remove-VMSwitch -Name "k8s-internal" -Force -ErrorAction SilentlyContinue
    Write-Host "NAT·스위치 삭제"
}
