# KR + NBV isolated regression

Preparation does not start the game or change the user's playset. The runner refuses to start while `hoi4.exe` is running. It temporarily points `launcher-settings.json` at this directory's ignored `profile/`, enables exactly Kaiserreich, the selected NBV folder and the generated test addon, and launches a new GER game.

From the workspace root:

```powershell
python -X utf8 .\nbv-test-workspace\kr-compat\prepare.py --mode tooltips
powershell -NoProfile -ExecutionPolicy Bypass -File .\nbv-test-workspace\kr-compat\run.ps1 -Mode tooltips
```

Modes: `open` opens, closes, and reopens page 1 without explicit localisation probes; `rows` visits all six pages and resolves each displayed row's name and value; `tooltips` also resolves the full `NBVRowTooltip` for every displayed metric. All modes check the remembered page after reopening. `rows` and `tooltips` leave page 6 visible during the final survival observation.

To reproduce a previous Workshop build, select that folder rather than altering current source:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\nbv-test-workspace\kr-compat\run.ps1 -Mode open -ModRoot 'E:\Steam\steamapps\workshop\content\394360\3826858105'
```

`prepare.py` accepts `--mod-root`, `--kr-root`, and `--mode`; `run.ps1` accepts the equivalent `-ModRoot`, `-KrRoot`, and `-Mode`, plus `-GameRoot`, `-TimeoutSeconds` (default and maximum 360) and `-ObserveSeconds` (default 30). The runner always prepares a fresh unique run ID and then waits for its own `KR_NBV_END` marker and a further 30 seconds of process survival, allowing the final open window to render.

Evidence is saved under `runs/<timestamp>-<mode>-<run-id>/`: the generated effect, preparation manifest, all game logs, concise markers, original launcher settings, and `result.json`. `KR_NBV_BEFORE_CELL` and `KR_NBV_BEFORE_TOOLTIP` identify the last attempted metric if the engine crashes mid-evaluation. Complete tooltips remain in `logs/game.log`, including their source lines.

On completion, error or timeout, `finally` stops only the exact PID/start time launched by this run, restores the original launcher bytes, and verifies the user's `dlc_load.json` SHA-256 did not change. If launcher settings were changed externally during the test, the runner leaves that external version intact and reports the original backup's evidence directory. A completed run has no assertion failures, the expected cell/tooltip counts, restored launcher settings and an unchanged user playset. Startup-only script success is not claimed as visual verification.
