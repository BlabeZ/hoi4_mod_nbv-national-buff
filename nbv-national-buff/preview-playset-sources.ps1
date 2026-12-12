[CmdletBinding()]
param(
    [string[]]$Keys,
    [string[]]$Focus,
    [ValidatePattern('^[A-Za-z][A-Za-z0-9]{2}$')][string]$Country,
    [ValidateRange(1, 2147483647)][int]$Limit,
    [switch]$AllMetrics,
    [switch]$Rebuild,
    [switch]$RequireCurrentPlayset,
    [string]$GameRoot = 'E:\Steam\steamapps\common\Hearts of Iron IV',
    [string]$UserDir = (Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Paradox Interactive\Hearts of Iron IV'),
    [string]$Output,
    [string]$Verify,
    [switch]$Launch
)
$ErrorActionPreference = 'Stop'
if ($Verify -and ($Output -or $Keys -or $Focus -or $Country -or $PSBoundParameters.ContainsKey('Limit') -or $AllMetrics -or $Rebuild)) {
    throw '复核已有目录时，请去掉 -Output、-Keys、-Focus、-Country、-Limit、-AllMetrics 和 -Rebuild。'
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
    if ($Rebuild) {
        Write-Output '正在按当前播放集重新生成补丁。'
        $options += '--rebuild'
    } else {
        Write-Output '正在核对播放集和上次的补丁。如果内容有变化，会自动重新生成。'
    }
    if ($AllMetrics) { $options += '--all-metrics' }
    if ($PSBoundParameters.ContainsKey('Limit')) { $options += @('--limit', $Limit) }
    if ($Keys) { $options += @('--keys', ($Keys -join ',')) }
    if ($Focus) { $options += @('--focus', ($Focus -join ',')) }
    if ($Country) { $options += @('--country', $Country) }
    if ($Output) { $options += @('--output', $Output) }
}
if ($Launch) { $options += '--fresh' }
if ($RequireCurrentPlayset) { $options += '--require-current-playset' }

$previousEncoding = [Console]::OutputEncoding
try {
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    $json = & python.exe @options
    if ($LASTEXITCODE -ne 0) { throw '无法准备或复核试玩目录，未启动游戏。' }
    $result = $json | ConvertFrom-Json
} finally {
    [Console]::OutputEncoding = $previousEncoding
}
switch ($result.playset_source) {
    'launcher' { Write-Output '启动器当前播放集与上次导出不同，已采用当前启用组合。' }
    'matched'  { Write-Output '启动器当前播放集与上次导出一致。' }
    'fallback' { Write-Warning '无法确认启动器当前组合，沿用上次导出的 dlc_load.json。' }
    'export'   { Write-Output '已读取上次导出的 dlc_load.json。' }
}
if ($Verify) { Write-Output '隔离试玩目录已复核。' }
elseif ($result.reused) { Write-Output '已复用核验通过的补丁，并新建独立试玩目录。' }
else { Write-Output '已重新生成补丁，并新建独立试玩目录。' }
Write-Output ('面板保留 {0} 项，{1} 项已接入来源，已追踪 {2} / {3} 条筛选后的可识别来源，其中 {4} 项覆盖该项的全部可识别候选。' -f $result.displayed, $result.metrics, $result.sources, $result.candidates, $result.fully_traced)
if ($result.over_budget) {
    Write-Warning ('名额不足，跳过 {0} 条来源明细。游戏合计仍可读取。可在生成前用 -Country SOV 等指定优先国家。' -f $result.over_budget)
}
if ($result.technology_checks) {
    Write-Output ('以上来源中有 {0} 条按研究状态判断的科技贡献，不占独立统计修正名额。' -f $result.technology_checks)
}
Write-Output ('试玩目录  ' + $result.output)
if ($result.repairs) {
    Write-Output ('隔离补丁已处理 {0} 个兼容文件，明细见补丁清单 repairs。原始文件保持原样。' -f $result.repairs.Count)
}
if ($Launch) {
    if (-not $result.verified) { throw '未通过复核，不能启动。' }
    if ($RequireCurrentPlayset -and $result.playset_source -notin 'matched','launcher') {
        throw '无法确认启动器当前播放集。请用原启动器确认播放集并退出启动器后重试。'
    }
    Write-Output '即将使用全新资料目录启动。进入地图后，点击右侧账本图标打开国家修正统计。请等游戏退出后再关闭此窗口。'
    & $runner -Profile $result.profile -GameRoot $GameRoot -Interactive
    $diagnostic = Join-Path $PSScriptRoot '..\nbv-test-workspace\trace-probe\diagnose_log.py'
    if ((Test-Path -LiteralPath $diagnostic) -and (Test-Path -LiteralPath (Join-Path $result.profile 'logs\error.log'))) {
        & python.exe -B -X utf8 $diagnostic --out $result.output --save
        if ($LASTEXITCODE -ne 0) { Write-Warning '游戏已经退出，日志来源核对未完成。' }
    }
} else {
    Write-Output '未启动游戏，没有改动日常播放集。'
    Write-Output ('使用 -Verify "{0}" -Launch 可复核后启动试玩。' -f $result.output)
}
