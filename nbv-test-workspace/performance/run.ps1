param([string]$Prepared = (Join-Path $PSScriptRoot 'prepared.json'), [int]$TimeoutSeconds = 1500, [string]$EndMarker = 'NBV_PERF_END')
$ErrorActionPreference = 'Stop'
$nbvMeta = Get-Content -LiteralPath $Prepared -Raw -Encoding UTF8 | ConvertFrom-Json
$nbvGame = 'E:\Steam\steamapps\common\Hearts of Iron IV'
$nbvConfig = Join-Path $nbvGame 'launcher-settings.json'
$nbvPlayset = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Paradox Interactive\Hearts of Iron IV\dlc_load.json'
function Hash([string]$Path) { (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash }
if (Get-Process hoi4 -ErrorAction SilentlyContinue) { throw 'HOI4 is running; no configuration changed.' }
$nbvOriginal = [IO.File]::ReadAllBytes($nbvConfig)
$nbvOriginalHash = Hash $nbvConfig
$nbvPlaysetHash = Hash $nbvPlayset
$nbvOriginalText = [Text.Encoding]::UTF8.GetString($nbvOriginal)
if (($nbvOriginalText.TrimStart([char]0xfeff) | ConvertFrom-Json).gameDataPath -ne '%USER_DOCUMENTS%/Paradox Interactive/Hearts of Iron IV') { throw 'Unexpected gameDataPath.' }
[IO.File]::WriteAllBytes((Join-Path $nbvMeta.run 'launcher-settings.original.json'), $nbvOriginal)
$nbvReplacement = '"gameDataPath": "' + $nbvMeta.profile.Replace('\', '/') + '"'
$nbvChanged = [regex]::Replace($nbvOriginalText, '"gameDataPath"\s*:\s*"[^"]*"', $nbvReplacement)
$nbvChild = $null
$nbvChildStart = $null
$nbvChangedHash = $null
$nbvComplete = $false
$nbvFailure = $null
try {
    if (Get-Process hoi4 -ErrorAction SilentlyContinue) { throw 'HOI4 started during preparation.' }
    [IO.File]::WriteAllText($nbvConfig, $nbvChanged, [Text.UTF8Encoding]::new($false))
    $nbvChangedHash = Hash $nbvConfig
    $nbvChild = Start-Process -FilePath (Join-Path $nbvGame 'hoi4.exe') -WorkingDirectory $nbvGame -ArgumentList '-quickstart','-nolauncher','-debug','-start_tag=GER' -WindowStyle Hidden -PassThru
    $nbvChildStart = $nbvChild.StartTime
    @{ pid=$nbvChild.Id; started=$nbvChildStart.ToString('o'); run=$nbvMeta.run } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $nbvMeta.run 'process.json') -Encoding UTF8
    Write-Output ('PERF PID=' + $nbvChild.Id + ' run=' + $nbvMeta.run)
    $nbvDeadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $nbvDeadline) {
        $nbvChild.Refresh()
        if ($nbvChild.HasExited) { throw 'Owned test game exited before completion.' }
        $nbvLog = Join-Path $nbvMeta.profile 'logs\game.log'
        if (Test-Path -LiteralPath $nbvLog) {
            $nbvText = Get-Content -LiteralPath $nbvLog -Raw -ErrorAction SilentlyContinue
            if ($nbvText -and $nbvText.Contains($EndMarker)) { $nbvComplete = $true; break }
        }
        Start-Sleep -Seconds 2
    }
    if (-not $nbvComplete) { throw 'Performance test timed out.' }
} catch { $nbvFailure = $_.Exception.Message }
finally {
    if ($nbvChild -and $nbvChildStart) {
        $nbvActive = Get-Process -Id $nbvChild.Id -ErrorAction SilentlyContinue
        if ($nbvActive -and $nbvActive.ProcessName -eq 'hoi4' -and [Math]::Abs(($nbvActive.StartTime - $nbvChildStart).TotalSeconds) -lt 2) {
            Stop-Process -Id $nbvActive.Id
            Wait-Process -Id $nbvActive.Id -Timeout 20 -ErrorAction SilentlyContinue
        }
    }
    if ($nbvChangedHash -and (Hash $nbvConfig) -eq $nbvChangedHash) { [IO.File]::WriteAllBytes($nbvConfig, $nbvOriginal) }
    $nbvResult = @{ completed=$nbvComplete; failure=$nbvFailure; launcher_restored=((Hash $nbvConfig) -eq $nbvOriginalHash); playset_unchanged=((Hash $nbvPlayset) -eq $nbvPlaysetHash); ended=(Get-Date).ToString('o'); run_id=$nbvMeta.run_id }
    $nbvResult | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $nbvMeta.run 'result.json') -Encoding UTF8
    $nbvResult | ConvertTo-Json
}
if ($nbvFailure) { throw $nbvFailure }
