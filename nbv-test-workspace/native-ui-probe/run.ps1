param(
    [ValidateSet('vanilla', 'kr')][string]$Dataset = 'vanilla',
    [string]$GameRoot = 'E:\Steam\steamapps\common\Hearts of Iron IV',
    [ValidateRange(30, 1800)][int]$TimeoutSeconds = 1200,
    [ValidateRange(10, 120)][int]$ObserveSeconds = 30
)
$ErrorActionPreference = 'Stop'
function Get-NbvHash([string]$Path) {
    if (Test-Path -LiteralPath $Path) { return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash }
    return '<absent>'
}
function Read-NbvSharedText([string]$Path) {
    $nbvReader = $null
    try {
        $nbvStream = [IO.FileStream]::new($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
        $nbvReader = [IO.StreamReader]::new($nbvStream)
        return $nbvReader.ReadToEnd()
    } catch { return '' }
    finally { if ($nbvReader) { $nbvReader.Dispose() } }
}
if (Get-Process hoi4 -ErrorAction SilentlyContinue) { throw 'HOI4 is running; no settings changed.' }
$nbvBase = $PSScriptRoot
$nbvConfig = Join-Path $GameRoot 'launcher-settings.json'
$nbvPlayset = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Paradox Interactive\Hearts of Iron IV\dlc_load.json'
$nbvOriginalBytes = [IO.File]::ReadAllBytes($nbvConfig)
$nbvOriginalHash = Get-NbvHash $nbvConfig
$nbvPlaysetHash = Get-NbvHash $nbvPlayset
$nbvOriginalText = [Text.Encoding]::UTF8.GetString($nbvOriginalBytes)
$nbvOriginalData = ($nbvOriginalText.TrimStart([char]0xfeff) | ConvertFrom-Json).gameDataPath
if ($nbvOriginalData -ne '%USER_DOCUMENTS%/Paradox Interactive/Hearts of Iron IV') {
    throw 'Unexpected current launcher gameDataPath; no settings changed.'
}
& python -X utf8 (Join-Path $nbvBase 'prepare.py') --dataset $Dataset
if ($LASTEXITCODE -ne 0) { throw 'Isolated profile preparation failed.' }
$nbvPrepared = Get-Content -LiteralPath (Join-Path $nbvBase 'prepared.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$nbvRunId = $nbvPrepared.run_id
$nbvProfile = $nbvPrepared.profile
$nbvLog = Join-Path $nbvProfile 'logs\game.log'
$nbvArchive = Join-Path $nbvBase ('runs\' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + $Dataset + '-' + $nbvRunId.Substring(0, 8))
New-Item -ItemType Directory -Path $nbvArchive -Force | Out-Null
[IO.File]::WriteAllBytes((Join-Path $nbvArchive 'launcher-settings.original.json'), $nbvOriginalBytes)
Copy-Item -LiteralPath (Join-Path $nbvBase 'prepared.json') -Destination $nbvArchive
Copy-Item -LiteralPath (Join-Path $nbvPrepared.addon 'common\scripted_effects\nbv_native_probe.txt') -Destination $nbvArchive
Copy-Item -LiteralPath $nbvPrepared.addon -Destination (Join-Path $nbvArchive 'addon') -Recurse
$nbvReplacement = '"gameDataPath": "' + $nbvProfile.Replace('\', '/') + '"'
$nbvChangedText = [regex]::Replace($nbvOriginalText, '"gameDataPath"\s*:\s*"[^"]*"', $nbvReplacement)
$nbvChild = $null
$nbvChildStart = $null
$nbvChangedHash = $null
$nbvComplete = $false
$nbvEndSeen = $false
$nbvEndAt = $null
$nbvEarlyExit = $false
$nbvFailure = $null
$nbvContent = ''
$nbvStartTime = Get-Date
$nbvResult = [ordered]@{
    run_id = $nbvRunId; dataset = $Dataset; addon = $nbvPrepared.addon
    started = $nbvStartTime.ToString('o'); pid = $null; end_marker = $false; completed = $false
    process_exited_early = $false; exit_code = $null; observed_after_end_seconds = 0
    launcher_original_hash = $nbvOriginalHash; user_playset_original_hash = $nbvPlaysetHash
    launcher_restored = $false; user_playset_unchanged = $false; failure = $null
}
try {
    # Avoid racing a newly launched user game after preparation.
    if (Get-Process hoi4 -ErrorAction SilentlyContinue) { throw 'HOI4 started during preparation; no settings changed.' }
    if ((Get-NbvHash $nbvConfig) -ne $nbvOriginalHash) { throw 'Launcher settings changed during preparation; no settings changed.' }
    [IO.File]::WriteAllText($nbvConfig, $nbvChangedText, [Text.UTF8Encoding]::new($false))
    $nbvChangedHash = Get-NbvHash $nbvConfig
    $nbvChild = Start-Process -FilePath (Join-Path $GameRoot 'hoi4.exe') -WorkingDirectory $GameRoot -ArgumentList '-quickstart', '-nolauncher', '-debug', '-start_tag=GER' -WindowStyle Hidden -PassThru
    $nbvChildStart = $nbvChild.StartTime
    $nbvResult.pid = $nbvChild.Id
    Write-Output ('Started isolated native UI probe PID ' + $nbvChild.Id + '; evidence: ' + $nbvArchive)
    $nbvDeadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $nbvDeadline) {
        $nbvChild.Refresh()
        if ($nbvChild.HasExited) {
            $nbvEarlyExit = $true
            $nbvResult.exit_code = $nbvChild.ExitCode
            throw ('Isolated game process exited early with exit code ' + $nbvChild.ExitCode)
        }
        if (Test-Path -LiteralPath $nbvLog) {
            $nbvContent = Read-NbvSharedText $nbvLog
            if ((Test-Path -LiteralPath $nbvPrepared.stop_file)) {
                $nbvEndSeen = $true
                if (-not $nbvEndAt) {
                    $nbvEndAt = Get-Date
                    Write-Output ('Stop marker found; closing experiment in ' + $ObserveSeconds + ' seconds.')
                }
                if (((Get-Date) - $nbvEndAt).TotalSeconds -ge $ObserveSeconds) { $nbvComplete = $true; break }
            }
        }
        Start-Sleep -Seconds 2
    }
    if (-not $nbvComplete) { throw ('Test did not complete and remain alive within ' + $TimeoutSeconds + ' seconds.') }
} catch {
    $nbvFailure = $_.Exception.Message
} finally {
    # Stop only our original PID with its original start time; never other game processes.
    if ($nbvChild -and $nbvChildStart) {
        $nbvActive = Get-Process -Id $nbvChild.Id -ErrorAction SilentlyContinue
        if ($nbvActive -and $nbvActive.ProcessName -eq 'hoi4' -and [Math]::Abs(($nbvActive.StartTime - $nbvChildStart).TotalSeconds) -lt 2) {
            Stop-Process -Id $nbvActive.Id
            Wait-Process -Id $nbvActive.Id -Timeout 20 -ErrorAction SilentlyContinue
        }
    }
    $nbvCurrentHash = Get-NbvHash $nbvConfig
    if ($nbvChangedHash -and $nbvCurrentHash -eq $nbvChangedHash) {
        [IO.File]::WriteAllBytes($nbvConfig, $nbvOriginalBytes)
    } elseif ($nbvCurrentHash -ne $nbvOriginalHash) {
        $nbvFailure = 'Launcher settings changed externally; did not overwrite them. Original backup is in the evidence directory.'
    }
    $nbvResult.launcher_restored = (Get-NbvHash $nbvConfig) -eq $nbvOriginalHash
    $nbvResult.user_playset_unchanged = (Get-NbvHash $nbvPlayset) -eq $nbvPlaysetHash
    if (-not $nbvResult.launcher_restored -or -not $nbvResult.user_playset_unchanged) {
        $nbvFailure = 'Cleanup verification failed. ' + $nbvFailure
    }
    $nbvLogs = Join-Path $nbvProfile 'logs'
    if (Test-Path -LiteralPath $nbvLogs) {
        New-Item -ItemType Directory -Path (Join-Path $nbvArchive 'logs') -Force | Out-Null
        Get-ChildItem -LiteralPath $nbvLogs -File | ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $nbvArchive 'logs') -ErrorAction Continue }
    }
    if (Test-Path -LiteralPath $nbvLog) { $nbvContent = Read-NbvSharedText $nbvLog }
    $nbvResult.end_marker = (Test-Path -LiteralPath $nbvPrepared.stop_file)
    $nbvResult.completed = $nbvComplete -and (-not $nbvFailure)
    $nbvResult.process_exited_early = $nbvEarlyExit
    if ($nbvEndAt) { $nbvResult.observed_after_end_seconds = [Math]::Round(((Get-Date) - $nbvEndAt).TotalSeconds, 1) }
    $nbvResult.failure = $nbvFailure
    $nbvResult.finished = (Get-Date).ToString('o')
    # completed means the experiment closed cleanly, not that visual assertions passed.
    $nbvResult.validation_mode = 'manual native UI observations; see observations.json'
    $nbvResult.ready = $nbvContent.Contains('NATIVE_PROBE_READY run=' + $nbvRunId)
    $nbvStatusMarkers = @($nbvContent -split '\r?\n' | Where-Object { $_ -match 'NATIVE_PROBE' })
    $nbvStatusMarkers | Set-Content -LiteralPath (Join-Path $nbvArchive 'markers.txt') -Encoding utf8
    $nbvResult | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $nbvArchive 'result.json') -Encoding utf8
    $nbvResult | ConvertTo-Json -Depth 6
    $nbvStatusMarkers | Select-Object -Last 25
    Write-Output ('Evidence: ' + $nbvArchive)
}
if ($nbvFailure) { throw $nbvFailure }
