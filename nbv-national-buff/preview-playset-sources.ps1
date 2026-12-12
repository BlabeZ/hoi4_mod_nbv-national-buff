[CmdletBinding()]
param(
    [string[]]$Keys,
    [string[]]$Focus,
    [ValidateRange(1, 2147483647)][int]$Limit = 256,
    [string]$GameRoot = 'E:\Steam\steamapps\common\Hearts of Iron IV',
    [string]$UserDir = (Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Paradox Interactive\Hearts of Iron IV'),
    [string]$Output,
    [string]$Verify,
    [switch]$Launch
)
$ErrorActionPreference = 'Stop'
if ($Verify -and ($Output -or $Keys -or $Focus -or $PSBoundParameters.ContainsKey('Limit'))) {
    throw '复核已有目录时，请去掉 -Output、-Keys、-Focus 和 -Limit。'
}
$tool = Join-Path $PSScriptRoot 'tools\preview_trace.py'
$runner = Join-Path $PSScriptRoot '..\nbv-test-workspace\trace-probe\run.ps1'
if ($Launch -and -not (Test-Path -LiteralPath $runner -PathType Leaf)) {
    throw '找不到隔离启动脚本，请在完整项目中运行。'
}
$options = @('-B', '-X', 'utf8', $tool, '--json', '--game-root', $GameRoot, '--user-dir', $UserDir)
if ($Verify) {
    Write-Output '正在核对播放集、补丁和隔离目录。'
    $options += @('--verify', $Verify)
} else {
    Write-Output '正在扫描播放集并准备独立试玩目录，大型模组可能需要多等一会儿。'
    $options += @('--limit', $Limit)
    if ($Keys) { $options += @('--keys', ($Keys -join ',')) }
    if ($Focus) { $options += @('--focus', ($Focus -join ',')) }
    if ($Output) { $options += @('--output', $Output) }
}
if ($Launch) { $options += '--fresh' }

$previousEncoding = [Console]::OutputEncoding
try {
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    $json = & python.exe @options
    if ($LASTEXITCODE -ne 0) { throw '无法准备或复核试玩目录，未启动游戏。' }
    $result = $json | ConvertFrom-Json
} finally {
    [Console]::OutputEncoding = $previousEncoding
}
if ($result.verified) { Write-Output '隔离试玩目录已复核。' }
else { Write-Output '隔离试玩目录已生成。' }
Write-Output ('已选 {0} / {1} 条候选来源，涉及 {2} 项修正。' -f $result.sources, $result.candidates, $result.metrics)
Write-Output ('试玩目录  ' + $result.output)
if ($Launch) {
    if (-not $result.verified) { throw '未通过复核，不能启动。' }
    Write-Output '即将使用全新资料目录启动。进入地图后，点击右侧“来源”。请等游戏退出后再关闭此窗口。'
    & $runner -Profile $result.profile -GameRoot $GameRoot -Interactive
} else {
    Write-Output '未启动游戏，没有改动日常播放集。'
    Write-Output ('使用 -Verify "{0}" -Launch 可复核后启动试玩。' -f $result.output)
}
