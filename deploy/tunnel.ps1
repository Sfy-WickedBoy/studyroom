#requires -Version 7.0
param([switch]$Disconnect, [switch]$NoBrowser)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$runtime = Join-Path $env:LOCALAPPDATA 'Studyroom'
$ticket = Join-Path $runtime 'tunnel.json'
$ssh = Join-Path $env:SystemRoot 'System32\OpenSSH\ssh.exe'
$identity = Join-Path $HOME '.ssh\studyroom_tunnel_ed25519'
$pins = Join-Path $HOME '.ssh\studyroom_known_hosts'
$configFile = Join-Path $PSScriptRoot '..\studyroom.local'

function Get-StudyroomTunnel {
    if (-not (Test-Path -LiteralPath $ticket)) { return }
    $saved = Get-Content -LiteralPath $ticket -Raw | ConvertFrom-Json
    $candidate = Get-Process -Id $saved.id -ErrorAction SilentlyContinue
    if ($candidate -and $candidate.Path -eq $ssh -and
        $candidate.StartTime.ToUniversalTime().Ticks -eq $saved.started) {
        $command = (Get-CimInstance Win32_Process -Filter "ProcessId = $($candidate.Id)").CommandLine
        if ($command -and $command.Contains('studyroom-tunnel@') -and
            $command.Contains('studyroom_tunnel_ed25519')) {
            return $candidate
        }
    }
}

function Test-StudyroomServer([int]$Port) {
    try {
        $health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -NoProxy -TimeoutSec 3
        return $health.ok -and $health.app -eq 'studyroom'
    } catch {
        return $false
    }
}

function Start-StudyroomTunnel {
    $current = Get-StudyroomTunnel
    if ($Disconnect) {
        if ($current) {
            Stop-Process -InputObject $current -ErrorAction Stop
            $null = $current.WaitForExit(5000)
        }
        if (Test-Path -LiteralPath $ticket) { Remove-Item -LiteralPath $ticket }
        Write-Host '本机连接已断开。Studyroom 仍在服务器上运行。'
        return
    }
    foreach ($path in @($configFile, $identity, $pins, $ssh)) {
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
            throw "缺少连接文件 $path。请查看 docs/server.md。"
        }
    }
    $settings = Get-Content -Raw -LiteralPath $configFile | ConvertFrom-Json
    $address = [ipaddress]::Parse($settings.server)
    $localPort = [int]$settings.localPort
    $sshPort = [int]$settings.port
    if ($address.AddressFamily -ne [Net.Sockets.AddressFamily]::InterNetwork -or
        $localPort -lt 1024 -or $localPort -gt 65535 -or $sshPort -lt 1 -or $sshPort -gt 65535) {
        throw '请检查 studyroom.local 中的服务器 IPv4 地址和端口。'
    }
    if ($current) {
        if (-not (Test-StudyroomServer $localPort)) {
            throw '原连接暂时没有响应。请先双击“断开服务器版”，然后再连接。'
        }
    } else {
        $listeners = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
        if ($localPort -in $listeners.Port) {
            throw "本机端口 $localPort 已被占用。请在 studyroom.local 中更改 localPort。"
        }
        $null = New-Item -ItemType Directory -Path $runtime -Force
        $log = Join-Path $runtime 'tunnel.log'
        $options = @(
            '-F', 'none', '-N', '-T', '-p', $sshPort, '-E', ('"{0}"' -f $log),
            '-i', ('"{0}"' -f $identity), '-o', ('"UserKnownHostsFile={0}"' -f $pins),
            '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'IdentityAgent=none',
            '-o', 'StrictHostKeyChecking=yes', '-o', 'UpdateHostKeys=no',
            '-o', 'ExitOnForwardFailure=yes', '-o', 'ConnectTimeout=10',
            '-o', 'ServerAliveInterval=20', '-o', 'ServerAliveCountMax=3',
            '-L', "localhost:${localPort}:127.0.0.1:18173", "studyroom-tunnel@$address"
        )
        $tunnel = Start-Process -WindowStyle Hidden -FilePath $ssh -ArgumentList $options -PassThru
        try {
            $started = $tunnel.StartTime.ToUniversalTime().Ticks
            $limit = [datetime]::UtcNow.AddSeconds(18)
            while (-not $tunnel.HasExited -and [datetime]::UtcNow -lt $limit) {
                Start-Sleep -Milliseconds 300
                if (Test-StudyroomServer $localPort) { break }
            }
            if ($tunnel.HasExited -or -not (Test-StudyroomServer $localPort)) {
                throw "连接服务器失败。请检查网络、SSH 主机指纹和日志 $log。"
            }
            @{ id = $tunnel.Id; started = $started } | ConvertTo-Json | Set-Content -LiteralPath $ticket
        } catch {
            if (-not $tunnel.HasExited) { Stop-Process -InputObject $tunnel }
            throw
        }
    }
    $url = "http://localhost:$localPort/"
    Write-Host "已通过 SSH 连接服务器版 Studyroom  $url"
    if (-not $NoBrowser) { Start-Process -FilePath $url }
}

Start-StudyroomTunnel
