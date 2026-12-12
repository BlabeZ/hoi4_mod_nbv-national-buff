[CmdletBinding(DefaultParameterSetName = 'Probe')]
param(
    [Parameter(Mandatory = $true)][string]$Profile,
    [Parameter(Mandatory = $true, ParameterSetName = 'Probe')][ValidateNotNullOrEmpty()][string]$Marker,
    [Parameter(Mandatory = $true, ParameterSetName = 'Review')][switch]$ReviewUI,
    [Parameter(Mandatory = $true, ParameterSetName = 'Play')][switch]$Interactive,
    [string]$GameRoot = 'E:\Steam\steamapps\common\Hearts of Iron IV',
    [Parameter(ParameterSetName = 'Probe')][Parameter(ParameterSetName = 'Review')]
    [ValidatePattern('^[A-Za-z0-9]{3}$')][string]$Tag = 'GER',
    [ValidateRange(1, 3600)][int]$TimeoutSeconds = 300,
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$utf8 = [Text.UTF8Encoding]::new($false, $true)

function Get-TraceHash([byte[]]$Bytes) {
    $algorithm = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($algorithm.ComputeHash($Bytes)).Replace('-', '') }
    finally { $algorithm.Dispose() }
}

function Get-TraceFileHash([string]$Path) {
    return Get-TraceHash ([IO.File]::ReadAllBytes($Path))
}

function Write-TraceEvidence([string]$Path, [byte[]]$Bytes) {
    $stream = [IO.File]::Open($Path, 'CreateNew', 'Write', 'None')
    try {
        $stream.Write($Bytes, 0, $Bytes.Length)
        $stream.Flush($true)
    } finally { $stream.Dispose() }
}

function Set-TraceSettings([string]$ExpectedHash, [byte[]]$Bytes) {
    # Stage on the same volume so an interrupted write cannot truncate the live JSON.
    $stage = Join-Path $GameRoot ('launcher-settings.nbv-' + [guid]::NewGuid() + '.tmp')
    Write-TraceEvidence $stage $Bytes
    try {
        if ((Get-TraceFileHash $settings) -ne $ExpectedHash) {
            throw 'Launcher settings changed externally. No overwrite attempted.'
        }
        # Windows PowerShell converts an ordinary $null to the empty path.
        [IO.File]::Replace($stage, $settings, [NullString]::Value)
    } finally {
        if ([IO.File]::Exists($stage)) { [IO.File]::Delete($stage) }
    }
}

function Assert-TraceIdle {
    $busy = Get-Process | Where-Object {
        $_.ProcessName -match '^(hoi4.*|dowser|paradox[ -]?launcher.*|bootstrapper-v2)$'
    }
    if ($busy) { throw ('Game or launcher active: ' + ($busy.ProcessName -join ', ')) }
}

function Test-TraceMarker {
    if (-not [IO.File]::Exists($gameLog)) { return $false }
    try {
        $stream = [IO.File]::Open($gameLog, 'Open', 'Read', 'ReadWrite')
        try {
            $reader = [IO.StreamReader]::new($stream)
            try { return $reader.ReadToEnd().Contains($Marker) }
            finally { $reader.Dispose() }
        } finally { $stream.Dispose() }
    } catch [IO.IOException] { return $false }
}

function Get-TraceStartupLog {
    # The profile had no previous logs. Read a byte because Windows can defer
    # file metadata updates while the engine holds its log handles open.
    foreach ($name in 'system.log', 'code_revisions.log', 'game.log', 'setup.log') {
        $path = Join-Path $logs $name
        if (-not [IO.File]::Exists($path)) { continue }
        try {
            $stream = [IO.File]::Open($path, 'Open', 'Read', 'ReadWrite')
            try { if ($stream.ReadByte() -ge 0) { return $name } }
            finally { $stream.Dispose() }
        } catch [IO.IOException] { continue }
    }
}

function Restore-TraceSettings {
    # In play mode the final check is read-only once the early restore succeeds.
    if (-not $result.launcher_restored -and (Get-TraceFileHash $settings) -eq $changedHash) {
        Set-TraceSettings $changedHash $original
    }
    $result.launcher_restored = ((Get-TraceFileHash $settings) -eq $originalHash)
    if (-not $result.launcher_restored) { throw "Unexpected launcher settings. Backup: $backup" }
}

if (-not $Interactive -and -not $ReviewUI -and ([string]::IsNullOrWhiteSpace($Marker) -or $Marker -match '[\r\n]')) {
    throw 'Supply a non-empty, single-line marker.'
}
if ($Profile -notmatch '^[A-Za-z]:[\\/]') { throw 'Profile must be an absolute local path.' }
$Profile = (Get-Item -LiteralPath $Profile).FullName
$GameRoot = (Get-Item -LiteralPath $GameRoot).FullName
$settings = Join-Path $GameRoot 'launcher-settings.json'
$exe = Join-Path $GameRoot 'hoi4.exe'
$daily = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Paradox Interactive\Hearts of Iron IV'
$playset = Join-Path $daily 'dlc_load.json'
$probePlayset = Join-Path $Profile 'dlc_load.json'
$logs = Join-Path $Profile 'logs'
$gameLog = Join-Path $logs 'game.log'
$backup = Join-Path $Profile 'launcher-settings.original.json'
$report = Join-Path $Profile 'result.json'
$launch = Join-Path $Profile 'launch.json'
$reviewDone = Join-Path $Profile 'review.done'
foreach ($path in @($daily, $GameRoot)) {
    $prefix = $path.TrimEnd('\') + '\'
    if (($Profile + '\').StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase) -or
        $prefix.StartsWith($Profile.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Profile must be separate from daily data and the game installation.'
    }
}
foreach ($file in @($exe, $settings, $playset, $probePlayset)) {
    if (-not [IO.File]::Exists($file)) { throw "Required file missing: $file" }
}
for ($parent = [IO.DirectoryInfo]::new($Profile); $parent; $parent = $parent.Parent) {
    if ($parent.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw 'Profile must not use junctions or symbolic links.'
    }
}
foreach ($item in Get-ChildItem -LiteralPath $Profile -Force) {
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw "Linked profile entry: $($item.FullName)"
    }
}
if ((Test-Path -LiteralPath $logs) -and (Get-ChildItem -LiteralPath $logs -Force)) {
    throw 'Non-empty logs directory. Use a fresh profile.'
}
foreach ($file in @($backup, $report, $launch, $reviewDone)) {
    if (Test-Path -LiteralPath $file) { throw "Refusing to overwrite evidence: $file" }
}
$probeData = [IO.File]::ReadAllText($probePlayset) | ConvertFrom-Json
if ($probeData.enabled_mods -isnot [array]) { throw 'Invalid probe dlc_load.json: expected enabled_mods array.' }
if ($Interactive) {
    if (-not [IO.File]::Exists((Join-Path $Profile 'settings.txt'))) {
        throw 'The isolated player profile needs its own settings.txt.'
    }
    foreach ($entry in $probeData.enabled_mods) {
        if ($entry -notmatch '^mod[/\\][^\\/:]+\.mod$' -or
            $entry -match '[/\\](nbx_sample|nbv_trace_overhaul)\.mod$' -or
            -not [IO.File]::Exists((Join-Path $Profile $entry))) {
            throw "Missing or unsafe interactive registration: $entry"
        }
    }
}
$Tag = $Tag.ToUpperInvariant()
$mutexName = 'Global\NBV_HOI4_Trace_' + (Get-TraceHash $utf8.GetBytes($GameRoot.ToUpperInvariant()))
$mutex = [Threading.Mutex]::new($false, $mutexName)
$locked = $false
try {
    try { $locked = $mutex.WaitOne(0) }
    catch [Threading.AbandonedMutexException] { $locked = $true }
    if (-not $locked) { throw 'Another probe owns the launcher settings.' }
    Assert-TraceIdle
    $original = [IO.File]::ReadAllBytes($settings)
    $originalHash = Get-TraceHash $original
    $playsetHash = Get-TraceFileHash $playset
    $originalText = $utf8.GetString($original)
    $data = $originalText.TrimStart([char]0xfeff) | ConvertFrom-Json
    $expected = '%USER_DOCUMENTS%/Paradox Interactive/Hearts of Iron IV'
    $pattern = [regex]'("gameDataPath"\s*:\s*")([^"]*)"'
    $matchesFound = $pattern.Matches($originalText)
    if ($data.gameDataPath -cne $expected -or $matchesFound.Count -ne 1 -or
        $matchesFound[0].Groups[2].Value -cne $expected) {
        throw "Unexpected gameDataPath. Leave existing session untouched: $($data.gameDataPath)"
    }
    $target = $Profile.Replace('\', '/')
    $value = $matchesFound[0].Groups[2]
    $changedText = $originalText.Remove($value.Index, $value.Length).Insert($value.Index, $target)
    if (($changedText.TrimStart([char]0xfeff) | ConvertFrom-Json).gameDataPath -cne $target) {
        throw 'Could not encode the isolated profile.'
    }
    $changed = $utf8.GetBytes($changedText)
    $changedHash = Get-TraceHash $changed
    $result = [ordered]@{
        profile = $Profile; version = $data.rawVersion; tag = $Tag; marker = $Marker
        interactive = [bool]$Interactive; startup_log = $null; restored_before_exit = $false; exit_code = $null
        dry_run = [bool]$DryRun; started = [DateTime]::UtcNow.ToString('o')
        original_hash = $originalHash; changed_hash = $changedHash; playset_hash = $playsetHash
        pid = $null; process_start = $null; marker_seen = $false; process_stopped = $false
        ui_review = [bool]$ReviewUI; review_done = $false
        launcher_restored = $false; user_playset_unchanged = $false; completed = $false
        failure = $null
    }
    if ($Interactive) { $result.tag = $null; $result.marker = $null }
    if ($DryRun) { $result | ConvertTo-Json; return }

    Write-TraceEvidence $backup $original
    if ((Get-TraceFileHash $backup) -ne $originalHash) { throw 'Backup verification failed.' }
    $child = $null
    $errorsFound = [Collections.Generic.List[string]]::new()
    try {
        Assert-TraceIdle
        if ((Get-TraceFileHash $playset) -ne $playsetHash) { throw 'Daily playset changed before launch.' }
        Set-TraceSettings $originalHash $changed
        Assert-TraceIdle
        if ((Get-TraceFileHash $settings) -ne $changedHash) { throw 'Profile switch verification failed.' }
        if ($Interactive) {
            Write-Host 'Starting an isolated game. Keep this window open until you exit HOI4.'
            $child = Start-Process -FilePath $exe -WorkingDirectory $GameRoot -ArgumentList '-nolauncher' -WindowStyle Normal -PassThru
        } else {
            $arguments = '-quickstart', '-nolauncher', '-debug', "-start_tag=$Tag"
            $child = Start-Process -FilePath $exe -WorkingDirectory $GameRoot -ArgumentList $arguments -WindowStyle Hidden -PassThru
        }
        # Retain this exact process handle. Never stop a new process by name or PID.
        [void]$child.Handle
        $result.pid = $child.Id
        $result.process_start = $child.StartTime.ToUniversalTime().ToString('o')
        Write-TraceEvidence $launch $utf8.GetBytes(($result | ConvertTo-Json))
        $timer = [Diagnostics.Stopwatch]::StartNew()
        if ($Interactive) {
            while (-not ($result.startup_log = Get-TraceStartupLog)) {
                if ($child.HasExited) { throw "Game exited before isolated startup, code $($child.ExitCode)." }
                if ($timer.Elapsed.TotalSeconds -ge $TimeoutSeconds) {
                    throw 'No isolated startup log. Please exit the game without saving.'
                }
                Start-Sleep -Milliseconds 200
            }
            Restore-TraceSettings
            $result.restored_before_exit = -not $child.HasExited
            if ((Get-TraceFileHash $playset) -ne $playsetHash) { throw 'Daily playset changed during startup.' }
            Write-Host 'Isolated profile confirmed. Launcher settings restored. Waiting for normal game exit.'
            # No playtime limit, and interactive sessions are never force-closed.
            while (-not $child.WaitForExit(1000)) { }
            $result.exit_code = $child.ExitCode
            if ($result.exit_code -ne 0) { throw "Game exited with code $($result.exit_code)." }
        } else {
            while ($true) {
                if (-not $result.launcher_restored -and ($result.startup_log = Get-TraceStartupLog)) {
                    Restore-TraceSettings
                    $result.restored_before_exit = -not $child.HasExited
                }
                if ($ReviewUI) {
                    if ($result.startup_log -and [IO.File]::Exists($reviewDone)) {
                        $result.review_done = $true
                        break
                    }
                } elseif (Test-TraceMarker) { $result.marker_seen = $true; break }
                if ($child.HasExited) { throw "Game exited before marker, code $($child.ExitCode)." }
                if ($timer.Elapsed.TotalSeconds -ge $TimeoutSeconds) { throw "Timeout after $TimeoutSeconds seconds." }
                Start-Sleep -Milliseconds 500
            }
        }
    } catch { $errorsFound.Add($_.Exception.Message) }
    finally {
        try {
            if (-not $Interactive -and $child -and -not $child.HasExited) {
                $child.Kill()
                if (-not $child.WaitForExit(20000)) { throw 'Game did not stop in 20 seconds.' }
            }
            $result.process_stopped = (-not $child -or $child.HasExited)
        } catch { $errorsFound.Add($_.Exception.Message) }
        try { Restore-TraceSettings } catch { $errorsFound.Add($_.Exception.Message) }
        try {
            $result.user_playset_unchanged = ((Get-TraceFileHash $playset) -eq $playsetHash)
            if (-not $result.user_playset_unchanged) { throw 'Daily playset changed externally.' }
        } catch { $errorsFound.Add($_.Exception.Message) }
        $finished = $result.marker_seen -or $result.review_done -or
            ($Interactive -and $result.startup_log -and $result.exit_code -eq 0)
        if (-not $finished -and -not $errorsFound.Count) { $errorsFound.Add('Run interrupted.') }
        $result.completed = $finished -and $result.process_stopped -and
            $result.launcher_restored -and $result.user_playset_unchanged -and -not $errorsFound.Count
        $result.finished = [DateTime]::UtcNow.ToString('o')
        if ($errorsFound.Count) { $result.failure = $errorsFound -join ' / ' }
        $json = $result | ConvertTo-Json
        Write-TraceEvidence $report $utf8.GetBytes($json)
        Write-Output $json
    }
    if (-not $result.completed) { throw $result.failure }
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
