param(
    [ValidateSet('open', 'rows', 'tooltips')][string]$Mode = 'tooltips',
    [string]$ModRoot = (Join-Path $PSScriptRoot '..\..\nbv-national-buff'),
    [string]$KrRoot = 'E:\Steam\steamapps\workshop\content\394360\1521695605',
    [string]$GameRoot = 'E:\Steam\steamapps\common\Hearts of Iron IV',
    [ValidateRange(30, 360)][int]$TimeoutSeconds = 360,
    [ValidateRange(10, 120)][int]$ObserveSeconds = 30
)
$ErrorActionPreference = 'Stop'
if (Get-Process hoi4 -ErrorAction SilentlyContinue) { throw 'HOI4 is running; no settings changed.' }
$nbvFullBase = Join-Path $PSScriptRoot 'full-playset'
New-Item -ItemType Directory -Path $nbvFullBase -Force | Out-Null
# Reuse the current tested runner byte-for-byte, with its own PSScriptRoot.
# This leaves a concurrently inspected KR-only test's source/profile untouched.
$nbvFullRunner = Join-Path $nbvFullBase 'run.generated.ps1'
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'run.ps1') -Destination $nbvFullRunner -Force
$nbvPrepareShim = @'
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from prepare_playset import main
if __name__ == "__main__":
    main()
'@
[IO.File]::WriteAllText((Join-Path $nbvFullBase 'prepare.py'), $nbvPrepareShim, [Text.UTF8Encoding]::new($false))
$nbvAbsoluteModRoot = (Resolve-Path -LiteralPath $ModRoot).Path
& $nbvFullRunner -Mode $Mode -ModRoot $nbvAbsoluteModRoot -KrRoot $KrRoot -GameRoot $GameRoot -TimeoutSeconds $TimeoutSeconds -ObserveSeconds $ObserveSeconds
