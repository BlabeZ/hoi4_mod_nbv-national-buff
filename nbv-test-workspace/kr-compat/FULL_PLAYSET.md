# Full user-playset regression

This extension reads the user's `dlc_load.json` and each enabled `mod/*.mod`. It preserves the original order and descriptor metadata of every other mod. Workshop item `3826858105` and local copies of this NBV mod are replaced with one reference to the selected workspace source, at the first NBV entry's original position. Any duplicate NBV entries are removed; the test addon is appended once. The original disabled-DLC configuration is copied too.

Preparation writes only under `kr-compat/full-playset/`; it does not modify the current three-mod test profile, the user's playset or any subscribed mod directory:

```powershell
python -X utf8 .\nbv-test-workspace\kr-compat\prepare_playset.py --mode tooltips
```

After the other test/game exits:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\nbv-test-workspace\kr-compat\run-playset.ps1 -Mode tooltips
```

The wrapper generates an identical copy of the existing `run.ps1` inside `full-playset/`, plus a small preparation shim. Therefore it reuses the established 360-second timeout, PID/start-time guard, marker checks, final 30-second observation, launcher restoration and user playset hash verification without changing a running test's scripts or files. Generated runner/shim and runtime profile are ignored by Git. Evidence goes to `full-playset/runs/`.

`full-playset/prepared.json` records the original descriptor hashes, original order, isolated references and NBV replacements. With the user's current 23-mod selection, the result contains the same 22 other mods, one workspace NBV and one test addon: 24 enabled entries.

Preparation removes its own generated `.mod` files that are absent from the final enabled list, after verifying each target is inside this isolated `profile/mod/`. This includes the unused `kr.mod` emitted by the three-mod preparation helper: leaving it beside the enabled copied Kaiserreich descriptor can make the engine suppress Kaiserreich despite the correct enabled list. Preparation then requires exactly one descriptor per enabled entry and unique mod names. The manifest's `expected_active_mod_names` can be compared with the engine's `Active Mod:` lines; a correct `dlc_load.json` alone does not prove those mods actually loaded.
