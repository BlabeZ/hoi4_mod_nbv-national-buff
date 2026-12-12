# Steam expands %command% into one executable path and its original arguments.
# Keep these as data in $args. No caller-supplied command is evaluated or forwarded.
$ErrorActionPreference = 'Stop'

function Get-NbvSteamInstall {
    $key = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 394360'
    $root = Get-ItemPropertyValue -LiteralPath $key -Name InstallLocation
    if ($root -isnot [string] -or $root -notmatch '^[A-Za-z]:[\\/]') {
        throw '无法确认 Steam 中钢铁雄心 IV 的安装目录。'
    }
    $root = [IO.Path]::GetFullPath($root).TrimEnd('\')
    $settings = [IO.File]::ReadAllText((Join-Path $root 'launcher-settings.json')) | ConvertFrom-Json
    $appId = [IO.File]::ReadAllText((Join-Path $root 'steam_appid.txt')).Trim()
    if ($appId -cne '394360' -or $settings.gameId -cne 'hoi4' -or $settings.distPlatform -cne 'steam') {
        throw '安装目录中的游戏标识与 Steam 版钢铁雄心 IV 不符。'
    }
    foreach ($name in 'dowser.exe', 'hoi4.exe') {
        $file = Get-Item -LiteralPath (Join-Path $root $name)
        if ($file.PSIsContainer -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "游戏启动文件无效或使用了链接 $name"
        }
    }
    return $root
}

function Test-NbvSteamCommand([string]$Root, [string[]]$Command) {
    if ($Command.Count -lt 1 -or $Command.Count -gt 2) { return $false }
    $exe = $Command[0].Replace('/', '\')
    if ([string]::Equals($exe, (Join-Path $Root 'dowser.exe'), [StringComparison]::OrdinalIgnoreCase)) {
        return ($Command.Count -eq 1 -or $Command[1] -ceq '--')
    }
    if ([string]::Equals($exe, (Join-Path $Root 'hoi4.exe'), [StringComparison]::OrdinalIgnoreCase)) {
        return ($Command.Count -eq 1 -or $Command[1] -cin '-gdpr-compliant', '-nolauncher')
    }
    return $false
}

function Read-NbvLauncherChoice {
    if ([Console]::IsInputRedirected) { return $false }
    Write-Host '3 秒后自动扫描并进入隔离统计。按 L 打开原启动器，按回车直接扫描。'
    $timer = [Diagnostics.Stopwatch]::StartNew()
    while ($timer.Elapsed.TotalSeconds -lt 3) {
        if ([Console]::KeyAvailable) {
            $key = [Console]::ReadKey($true).Key
            if ($key -eq [ConsoleKey]::L) { return $true }
            if ($key -eq [ConsoleKey]::Enter) { break }
        }
        Start-Sleep -Milliseconds 50
    }
    return $false
}

try {
    $gameRoot = Get-NbvSteamInstall
    $checkOnly = $args.Count -gt 0 -and $args[0] -ceq '-CheckOnly'
    $command = $args
    if ($checkOnly) { $command = @($args | Select-Object -Skip 1) }
    if (-not (Test-NbvSteamCommand -Root $gameRoot -Command $command)) {
        throw '无法识别 Steam 启动命令。请检查游戏安装位置和启动选项，保留末尾的 %command%，去掉额外参数。'
    }
    $preview = Join-Path $PSScriptRoot 'preview-playset-sources.ps1'
    if ($checkOnly) {
        & $preview -GameRoot $gameRoot -RequireCurrentPlayset
        if (-not $?) { throw '启动前检查未通过。' }
        return
    }
    if (Read-NbvLauncherChoice) {
        Write-Host '本次打开原启动器。换好播放集后请关闭启动器，再从 Steam 点开始。'
        $launcher = Start-Process -FilePath (Join-Path $gameRoot 'dowser.exe') -WorkingDirectory $gameRoot -ArgumentList '--' -WindowStyle Normal -PassThru -Wait
        if ($launcher.ExitCode -ne 0) { throw "原启动器退出码为 $($launcher.ExitCode)。" }
    } else {
        & $preview -GameRoot $gameRoot -Launch -RequireCurrentPlayset
        if (-not $?) { throw '统计入口返回失败，请检查上方提示。' }
    }
} catch {
    Write-Host ('启动未完成。' + $_.Exception.Message) -ForegroundColor Red
    if (-not [Console]::IsInputRedirected) { Start-Sleep -Seconds 8 }
    exit 1
}
