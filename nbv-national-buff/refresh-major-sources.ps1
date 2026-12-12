param(
    [ValidateSet('kr', 'kr_lkmt', 'kx', 'kx_kxx')]
    [string[]]$Profiles = @('kr', 'kr_lkmt', 'kx', 'kx_kxx'),
    [string]$GameRoot = 'E:\Steam\steamapps\common\Hearts of Iron IV',
    [string]$WorkshopRoot = 'E:\Steam\steamapps\workshop\content\394360',
    [switch]$Install
)
$ErrorActionPreference = 'Stop'
if (Get-Process hoi4 -ErrorAction SilentlyContinue) {
    throw 'Exit HOI4 before regenerating its loaded source definitions.'
}
$nbvTools = Join-Path $PSScriptRoot 'tools'
& python -X utf8 (Join-Path $nbvTools 'build_major_mod_sources.py') --profiles @Profiles --game-root $GameRoot --workshop-root $WorkshopRoot
if ($LASTEXITCODE -ne 0) { throw 'Source scan failed; not installed.' }
foreach ($nbvStep in @('merge_mod_sources.py', 'build_mod.py')) {
    & python -X utf8 (Join-Path $nbvTools $nbvStep)
    if ($LASTEXITCODE -ne 0) { throw ('Generation failed: ' + $nbvStep + '; not installed.') }
}
& python -X utf8 (Join-Path $nbvTools 'validate_mod.py') --game-root $GameRoot
if ($LASTEXITCODE -ne 0) { throw 'Static validation failed; not installed.' }
if ($Install) {
    & (Join-Path $PSScriptRoot 'install-local.ps1')
    if (-not $?) { throw 'Local installation failed.' }
}
Write-Output 'Requested profiles regenerated; all audited packs merged and statically checked. Restart the game to load changes. A new upstream version still requires engine verification.'
