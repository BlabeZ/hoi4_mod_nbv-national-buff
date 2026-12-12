param(
    [string]$GameRoot = 'E:\Steam\steamapps\common\Hearts of Iron IV',
    [string]$WorkshopRoot = 'E:\Steam\steamapps\workshop\content\394360',
    [switch]$Install
)
$ErrorActionPreference = 'Stop'
if (Get-Process hoi4 -ErrorAction SilentlyContinue) {
    throw 'Exit HOI4 before regenerating its loaded source definitions.'
}
$nbvTools = Join-Path $PSScriptRoot 'tools'
& python -X utf8 (Join-Path $nbvTools 'build_major_mod_sources.py') --profiles kr kr_lkmt --game-root $GameRoot --workshop-root $WorkshopRoot
if ($LASTEXITCODE -ne 0) { throw 'KR/LKMT source scan failed; not installed.' }
foreach ($nbvStep in @('merge_mod_sources.py', 'build_mod.py')) {
    & python -X utf8 (Join-Path $nbvTools $nbvStep)
    if ($LASTEXITCODE -ne 0) { throw ('Generation or validation failed: ' + $nbvStep + '; not installed.') }
}
& python -X utf8 (Join-Path $nbvTools 'validate_mod.py') --game-root $GameRoot
if ($LASTEXITCODE -ne 0) { throw 'Static validation failed; not installed.' }
if ($Install) {
    & (Join-Path $PSScriptRoot 'install-local.ps1')
    if (-not $?) { throw 'Local installation failed.' }
}
Write-Output 'KR/LKMT sources regenerated and statically checked. New game definitions require a game restart; this command does not certify a new upstream version in the engine.'
