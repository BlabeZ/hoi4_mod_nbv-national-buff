# 从 Steam 启动时自动扫描播放集

只在工坊订阅、在启动器启用，不会运行扫描器。Windows 版的可选入口会在游戏启动前核对播放集，再进入带统计面板的独立游戏。已验证输入参数和补丁生成，尚未在 Steam 客户端点「开始」实测完整流程。**每次生成新的试玩资料目录，日常存档和上一次试玩的存档都不会自动带入。** 建议先新开单人局试用。

## 设置一次

1. 需要 Windows PowerShell 5.1 和可通过 `python.exe` 运行的 Python 3.9 或以上版本。先关闭游戏和 Paradox 启动器。使用[便携包](PORTABLE.md)时，完整解压后双击 `show-steam-option.cmd`，用它输出的命令替换第 3 步示例。
2. 按 [Steam 官方启动选项说明](https://help.steampowered.com/zh-cn/faqs/view/7D01-D2DD-D75E-2955)，在库中右键游戏，打开「属性」里的「通用」页面。先保存原来的启动选项，便于恢复。
3. 将下面一整行填入「启动选项」。这是本机项目位置，移动项目后要同步更新引号里的脚本路径。末尾的 `%command%` 原样保留，无需再加引号。不要拼接其他参数。

```text
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "D:\projects\hoi4_mod\1\dynamic\nbv-national-buff\steam-playset.ps1" %command%
```

这行命令只对本次启动的 PowerShell 放宽脚本执行限制，请使用自己信任的项目副本。脚本不会替你改 Steam 设置、快捷方式或注册表。要恢复通常的启动流程，删掉这行并放回原来的启动选项。

## 启动和切换播放集

- **进入统计**　点「开始」后等待 3 秒，或在命令窗口按回车。工具会核对当前播放集，检查补丁能否复用，必要时重新生成，然后直接进游戏。请保持窗口开启直到游戏退出。
- **更换组合**　在这 3 秒内聚焦命令窗口并按 **L**。这次会打开原启动器。选好播放集，确认改动已保存，关闭启动器，等 Steam 恢复「开始」后再次点击。直接在原启动器中点「开始」走的是普通游戏流程，本轮没有统计扫描。
- **扫描停止**　若启动器尚在写入、当前组合无法确认或生成失败，先关闭游戏和启动器再试。入口不会擅自改用旧组合启动。没有可用的命令窗口时，可暂时恢复 Steam 原启动选项以进入原启动器。

## 边界

Steam 在启动原启动器之前展开 `%command%`。脚本只接受本机注册的 Steam 游戏 394360 安装位置，核对游戏标识，并只识别 `dowser.exe`（可带 `--`）以及 `hoi4.exe`（可带 `-gdpr-compliant` 或 `-nolauncher`）。额外调试参数、其他程序和无法核实的安装位置会被拒绝。传入的命令不会被当作脚本执行。

统计模式沿用[独立试玩流程](README.md)。启动时会备份并临时切换安装目录里的 `launcher-settings.json`，确认独立目录开始写日志后立即恢复。强制终止窗口或断电可能中断恢复，备份位于本次 `runs/play-时间戳/profile/launcher-settings.original.json`。生成的补丁只供本机使用，不要把它上传到工坊。

## 不启动游戏的检查

如需先确认本机安装目录与当前播放集，可以在项目根目录的 PowerShell 中运行下面的命令。请将最后一个路径替换为实际 Steam 游戏目录里的 `dowser.exe`。此模式只核对 Steam 安装、检查播放集并准备独立资料目录，参数有误会停止，绝不会调用原启动器或游戏。请勿把 `-CheckOnly` 放进日常启动选项。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\nbv-national-buff\steam-playset.ps1 -CheckOnly "E:\Steam\steamapps\common\Hearts of Iron IV\dowser.exe" "--"
```

自动测试在临时目录模拟 Steam 参数、预览脚本和原启动器。本机已用实际注册的安装位置和当前播放集跑通 `-CheckOnly`。实际 Steam 客户端展开命令、键盘选择和点击「开始」后的完整流程仍待验证。
