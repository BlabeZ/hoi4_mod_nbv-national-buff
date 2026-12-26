国家修正统计 · 实时来源 0.7.0
Windows 10 / 11 x64 · 仅供本机单人研究

适用范围

仅支持本次核对的 Operation Postern 1.20.2.1.0f3f 文件。相同版本号的其他文件也可能不兼容。
输入文件 SHA-256
5245fe84a08de146b5dfce40814d2b71d0a2d4ed15e30168730e22fb9645a751

本机该输入文件在实验前就未通过 Windows 数字签名校验，原因未查明。
上面的校验值只用于识别版本，不能证明文件来自官方。请只使用你自己信任的本地副本。
安装程序和生成的程序均未签名。下载包没有游戏本体。游戏更新后请停用此模组并重新核对兼容性。
不要用于联机、铁人或重要存档。请退出游戏和启动器，先备份存档。

首次安装

1. 准备独立游戏副本和独立资料目录。仅复制游戏文件时，副本可能仍然共用日常资料目录。
   先核对副本的 launcher-settings.json 中 gameDataPath 指向测试资料目录。
2. 解压本包。把 mod 文件夹中的 nbv-live 文件夹和 nbv-live.mod 放到独立资料目录的 mod 文件夹。
   如有同名旧文件请先移出备份。只启用这版国家修正统计，避免同系列版本同时加载。
3. 双击 NBV-Setup.exe，选择独立游戏副本中的 hoi4.exe。核对路径后确认安装。
   安装程序会在同一文件夹保留 hoi4.exe.nbv-0.7.0.original 原件备份，核对后替换所选程序。
   它不改游戏资料路径、模组登记、播放集或存档。无需 Python、扫描器或常驻后台程序。
4. 以后直接从同一副本启动游戏即可。安装完成后不要删除原件备份。

使用

点击地图右侧的账本，选择分类，悬停查看来源或点击词条打开明细。
标题显示当前合计，右侧「上次统计」与列表在打开或刷新时更新。列表可能少显示几位小数。
合计为零也可能有正负来源。旧存档若只显示非零项，请切换为「全部词条」。
「上一页」「下一页」循环翻页。星号标出还能对照原版界面的 50 项。
「—」表示游戏没有列出来源。「?」表示没有匹配的修正。
若所有明细都显示 0、空白或原始代码，请停止使用，核对启动的程序、组件与播放集。
现有 528 项可显示当前游戏列出的模组来源。其他模组新增的修正类型不会自动加进菜单。

还原

退出游戏和启动器，停用本模组。再次运行同一安装程序，选中同一份 hoi4.exe，确认还原。
还原成功后原件备份会回到原文件名。再移除本次安装的 nbv-live 文件夹和 nbv-live.mod。
如果程序已更新、备份缺失或内容不匹配，安装程序会停止。请保留现有文件并检查来源，勿强行覆盖。
没有通过校验时不要运行刚生成的程序。安装程序不会联网修复游戏。

NBV Live 0.7.0 · Windows x64 · Local single-player experiment

Use a trusted, isolated copy of the exact file identified above and a separate game data directory.
The input tested here already failed the Windows signature check. The cause is unknown.
This hash identifies a specific file, not its provenance. The installer and modified build are unsigned.
Back up your saves. Avoid multiplayer, Ironman and important saves. Close the game and launcher.
Copy the contents of mod to your isolated profile's mod directory and enable only this NBV version.
Run NBV-Setup.exe once, select the copy's hoi4.exe and check the displayed path before confirming.
Keep the adjacent .original backup. Launch the copy normally. No helper is needed on later starts.
Open the ledger at the right edge of the map. Select a row for live contributions, even at zero.
The list is a snapshot. Refresh it to update the saved totals. Custom modifier types are not added to the menu.
To restore, close the game, disable the mod, run setup again and choose the same file. Remove only this mod.
If the version or backup has changed, stop and preserve the files. Never force a version mismatch.
