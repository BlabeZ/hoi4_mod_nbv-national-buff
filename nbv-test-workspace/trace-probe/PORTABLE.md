# 国家修正统计 · Windows 播放集预览

完整解压到可写的本地目录，保留压缩包里的目录结构。不要放进游戏安装目录、工坊或日常游戏资料目录。需要 Windows PowerShell 5.1、Steam 版《钢铁雄心 IV》和可通过 `python.exe` 运行的 Python 3.9 或以上版本。无需另装 Python 库。

## 第一次使用

1. 在原启动器中选好播放集，确认保存后关闭启动器和游戏。
2. 双击 `check-steam.cmd` 核对播放集并准备隔离目录。这一步不会打开游戏。
3. 双击 `preview-playset-sources.cmd` 进入试玩。看到倒计时后按回车可直接继续，按 L 可切回原启动器。请等游戏退出后再关闭命令窗口。
4. 建议新开单人局。进入地图后，点击右侧账本图标打开国家修正统计。打开面板或点「刷新」时会重新读取数据。鼠标悬停可看明细。合计来自游戏，明细只包含能识别且已接入的来源。

每次启动都新建独立资料目录，不带入日常或上次试玩的存档。工作目录位于 `nbv-test-workspace\trace-probe\runs`。启动时会备份并临时切换游戏安装目录的 `launcher-settings.json`，确认隔离启动后恢复。若意外断电或强制终止，请先检查本次目录下的 `profile\launcher-settings.original.json` 和 `profile\result.json`，再核对游戏安装目录的设置。

## 可选的 Steam 启动设置

双击 `show-steam-option.cmd`，复制输出的整行命令，保留末尾的 `%command%`。在 Steam 游戏属性的「通用」页面保存原启动选项，再粘贴这行命令。移动解压目录后需要重新生成。要恢复普通启动，放回原选项。工具不会代写 Steam 设置。

也可以在解压目录的 PowerShell 中打印命令。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\NBV.ps1 -Mode Option
```

## 指定游戏位置

上面的双击入口从 Windows 注册表读取 Steam 安装位置。若要手动指定路径，请进入解压目录，按实际安装位置修改第一行。下例只生成隔离资料。要启动游戏，在最后一行加上 `-Launch`。手动入口无法核实启动器当前播放集时会提示并使用上一次导出的组合。

```powershell
$game = '请替换成包含 hoi4.exe 的完整目录'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\nbv-national-buff\preview-playset-sources.ps1 -GameRoot $game
```

大型播放集超过默认的 80,000 条独立统计修正时，可在上面命令末尾加 `-Country SOV -Launch`，让苏联相关来源优先。也可用 `-Limit 30000` 减少接入数量。选择国家只影响超额时保留哪些来源，游戏中的国家仍由玩家选择。工具不会在游戏运行中持续扫描。

随包保留了项目原脚本，部分脚本内部有开发时的默认游戏位置。双击入口会传入本机安装位置。请勿把运行后生成的补丁、存档、日志或登记文件重新打包上传。生成补丁会改变该局校验和，联机、成就和旧存档兼容性未经确认。

## 来源与使用范围

本包仅供本地预览。统计界面与工具来自[国家修正统计 UI](https://github.com/BlabeZ/hoi4_mod_nbv-national-buff)。窗口、字体、账本和游戏原有图标由本机游戏提供。补丁在本机从当前启用组合生成。

数据图标来自 [Modifier Icons](https://steamcommunity.com/sharedfiles/filedetails/?id=2668048070)，原作者 **truck gaming**，以及 [Modifier Icons CN ver.](https://steamcommunity.com/sharedfiles/filedetails/?id=2671396187)，汉化作者 **1+1=⑨**。据项目《源码参考与移植改造说明》0.1.6，原作者页面允许其他模组使用并希望署名。包内保留统计面板所需的 343 张移植图标，另有 9 项引用游戏贴图。原作者的使用条款仍然适用，此处不授予额外许可。
