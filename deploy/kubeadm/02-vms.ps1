# Ubuntu 24.04 서버용 Gen2 VM 3대 생성 (관리자 PowerShell에서 실행)
#   powershell -ExecutionPolicy Bypass -File C:\finllm\mts-guardian\deploy\kubeadm\02-vms.ps1 -Iso D:\iso\ubuntu-24.04-live-server-amd64.iso
#   -Only k8s-cp   : 한 대만 만들어 켜 보기 (중첩 가상화 확인용, 처음엔 이걸로)
#   -Start         : 만든 뒤 바로 켬
param(
    [Parameter(Mandatory = $true)][string]$Iso,
    [string]$VmRoot = "C:\HyperV\mts-k8s",
    [string]$Only = "",
    [switch]$Start
)
$ErrorActionPreference = "Stop"
$SwitchName = "k8s-internal"

# 이름, vCPU, 메모리(GB), 디스크(GB)  — IP는 Ubuntu 설치 화면에서 지정 (docs/setup.md 22절)
$Nodes = @(
    @{ Name = "k8s-cp"; Cpu = 2; MemGB = 4; DiskGB = 60 },
    @{ Name = "k8s-w1"; Cpu = 2; MemGB = 5; DiskGB = 80 },
    @{ Name = "k8s-w2"; Cpu = 2; MemGB = 5; DiskGB = 80 }
)

if (-not (Test-Path $Iso)) { throw "ISO가 없음: $Iso" }
if (-not (Get-VMSwitch -Name $SwitchName -ErrorAction SilentlyContinue)) { throw "먼저 01-network.ps1 실행" }
New-Item -ItemType Directory -Force -Path $VmRoot | Out-Null

foreach ($n in $Nodes) {
    if ($Only -and $n.Name -ne $Only) { continue }
    if (Get-VM -Name $n.Name -ErrorAction SilentlyContinue) { Write-Host "있음: $($n.Name)"; continue }

    $vhd = Join-Path $VmRoot "$($n.Name).vhdx"
    New-VM -Name $n.Name -Generation 2 -MemoryStartupBytes ($n.MemGB * 1GB) `
           -NewVHDPath $vhd -NewVHDSizeBytes ($n.DiskGB * 1GB) `
           -SwitchName $SwitchName -Path $VmRoot | Out-Null
    Set-VMProcessor -VMName $n.Name -Count $n.Cpu
    # 쿠버네티스는 메모리가 줄었다 늘었다 하면 불안정 → 고정 메모리
    Set-VMMemory -VMName $n.Name -DynamicMemoryEnabled $false
    # Ubuntu는 Microsoft 서명이 아니라 UEFI CA 템플릿이 필요
    Set-VMFirmware -VMName $n.Name -SecureBootTemplate "MicrosoftUEFICertificateAuthority"
    Add-VMDvdDrive -VMName $n.Name -Path $Iso
    $dvd = Get-VMDvdDrive -VMName $n.Name
    Set-VMFirmware -VMName $n.Name -FirstBootDevice $dvd
    Set-VM -Name $n.Name -AutomaticCheckpointsEnabled $false -AutomaticStartAction Nothing -AutomaticStopAction ShutDown
    Write-Host "생성: $($n.Name)  $($n.Cpu)vCPU / $($n.MemGB)GB / $($n.DiskGB)GB"

    if ($Start) { Start-VM -Name $n.Name; Write-Host "시작: $($n.Name)" }
}

Get-VM | Where-Object { $_.Name -like "k8s-*" } | Select-Object Name, State, ProcessorCount, @{n = 'MemGB'; e = { $_.MemoryStartup / 1GB } }
Write-Host "`n화면 연결: vmconnect localhost <이름>   (Ubuntu 설치는 docs/setup.md 22절)"
