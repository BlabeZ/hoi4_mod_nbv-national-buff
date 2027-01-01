# 国家修正统计 · 原生读取实验版

**0.9.5 只维护成就整合版，播放集里只开一个「国家修正统计」。** 右上角从左到右依次为音乐、统计、陆军、海军、空军。点击带书页的柱状图打开统计。此包适用原版顶栏，请勿与改写顶栏或通知布局的模组叠加。目标为 Windows 最新正式版单人游戏和全 DLC。游戏读取当前启用的模组。普通科技扩展不会因数量变化停用成就。其他模组自带成就或覆盖成就规则时保留对方规则，统计仍可用。详见[判断条件、限制与实测](nbv-test-workspace/native-research/CURRENT.md)。

原六页会在「其他修正」下方按需显示「扩展修正」。无法判断领域或同时属于多个领域的模组词条单列在「其他」页。切换「仅看非零」后，空的扩展栏目会隐藏。[查看工业页实机图](nbv-test-workspace/native-research/evidence/seven-panel-0.9.5.jpg)

[本机 0.9.5 完整包](dist/local-only/NBV-Native-0.9.5-AE-local/)同时提供两种安装方式，选一种即可。内含游戏程序，仅用于本机隔离测试。请从可信来源取得整包。文件指纹可发现错版、缺件和混装，不能核实发布者身份。

- **手动维护**　先备份同版原件，按[安装与还原说明](nbv-test-workspace/native-research/CURRENT.md#手动安装与还原)复制 `game/hoi4.exe` 和一份配套模组。游戏更新后先在启动器关掉本模组。
- **自动维护**　完全退出游戏、启动器和 Steam，双击包内 `NBVSetup.exe`。首次安装接受同构建的官方程序或已识别的第三方成就版，分别保存首次备份和官方备份。安装后保留整包路径。每次从 Steam 开游戏时静默核对一次，交给 Paradox 启动器后退出。只接受与游戏精确匹配的成品。缺包或版本不符时，保留核实过的官方程序，撤下工具管理的界面和成就规则。暂停更新、恢复同版原件、撤回 Steam 入口和卸载使用[独立恢复工具](nbv-test-workspace/native-research/preflight/README.md#关闭界面暂停更新和恢复原版)。

**模组可以失效，但不能因为模组失效导致游戏无法启动。** 见[启动约束](AGENTS.md#核心原则与启动约束)和[验收要求](nbv-test-workspace/native-research/preflight/README.md#启动失败场景与验收要求)。本地整包含游戏文件，未发布，自动安装工具未装到日常环境。

## 0.8.9 本地替换版记录

**[开发源码](nbv-test-workspace/native-research/) · [实测、安装与还原](nbv-test-workspace/native-research/CURRENT.md) · [项目结构](https://github.com/BlabeZ/hoi4_mod_nbv-national-buff/tree/local/workspaces)**

0.8.9 对应 Windows 正式版 1.20.2.1 和全 DLC。成就整合包已包含 Achievement Enabler 的改动，勿叠加工坊替换程序。旧的本机整包没有安装器，程序未签名，仅供本机单人隔离测试。下列记录描述当时的手动安装和实测结果。

点右上角音乐键和陆军之间的柱状图打开统计，图标变绿。再点一次关闭。点词条可以查看每一笔贡献，合计为零时也能看正负抵消的来源。原侧栏账本已移除。0.8.9 保留 0.8.8 的新图标，调整了通知换行位置，解决展开播放器后暂停和下一首被挡住的问题。[修复前](nbv-test-workspace/native-research/evidence/topbar-088-occluded.jpg) · [修复后](nbv-test-workspace/native-research/evidence/topbar-089-open.jpg)

大型模组使用自己的成就系统，停用「原版成就（仅单人）」。只保留一个对应的统计界面，排在本体和汉化之后。切换时整套替换 `nbv-native` 和同名登记。原版与 Equestria at War 使用整包自带布局。本机 `dist/local-only/` 下的 `NBV-Topbar-0.8.9-base/`、`NBV-Topbar-0.8.9-kr/`、`NBV-Topbar-0.8.9-tno/` 和 `NBV-Topbar-0.8.9-cw/` 依次对应默认布局、Kaiserreich、TNO 和 Collapsing World。TNO 的地名键移到原音乐位置。

德国 1936 年非铁人新局和重启读档都显示可以获得成就。两次各加载 44/44 个独立 DLC，仍有归属和校验提示。未实测账号解锁。[两次启动记录](nbv-test-workspace/native-research/evidence/achievement-0.8.9.json)

中文、英文各通过 [528 项逐项核对](nbv-test-workspace/native-research/evidence/ger-0.8.9.json)。[Kaiserreich、Equestria at War](nbv-test-workspace/native-research/evidence/compatibility-0.8.9.json) 和 [TNO、Collapsing World](nbv-test-workspace/native-research/evidence/overhaul-0.8.9.json) 均已进入新局抽查统计功能。单独加载 CW 或 EAW 也会出现各自的电台组件报错。此版本仅在本机定型，未发布。性能优化留待后续。

## 0.8.0 历史验证 · 2026 年 12 月 25 日

以下路径记录当时的测试环境。0.8.0 两份整包和 0.8.8 四套界面已清理，`dist/local-only/` 仅保留 0.8.9 的两份整包和四套界面，需在本机单独保管。

[开发与测试结果](nbv-test-workspace/native-research/CURRENT.md) · [纯统计版](nbv-test-workspace/native-research/CURRENT-INSTALL.md) · [原版成就整合版](nbv-test-workspace/native-research/AE-INSTALL.md) · [核对记录](nbv-test-workspace/native-research/evidence/current-0.8.0.json)

`native` 让玩家选中一项国家修正，查看实际生效的来源和各自的贡献，哪怕正负数值恰好抵消。当前版本采用**一次替换 EXE，功能和界面留在外置模组**的结构。隔离测试目录为 `dist/local-only/NBV-Native-0.8.0-dev/`。其中 `game/hoi4.exe` 含本机游戏文件，未经签名，仅限本机使用，已排除在 Git 之外。玩家无需运行常驻工具。生成式安装方案留到功能定型后再评估。

保留六页 528 项和 50 个原版对照入口，新增可按分类翻页的「扩展修正」。已按原版和四个大型模组的文件做离线检查。

12 月 25 日通过 Steam 和 Paradox 启动器两次启动本机整合版。两份新日志均逐名确认 **44/44 个独立 DLC** 和两个本地模组，仍有归属及校验警告。第一次到[主菜单](nbv-test-workspace/native-research/evidence/dlc-0.8.0-ae-20261225-2206.txt)，第二次进入[德国 1936 年非铁人新局](nbv-test-workspace/native-research/evidence/ger-0.8.0-ae-20261225-2231.txt)。暂停时抽查了情报机构、军工机构、特别项目和统计面板六个分类。民政情报合计为零时仍能看到三笔相抵的修正。开局和局内均显示可以获得成就，未测试账号实际解锁。

[原版成就整合候选版](nbv-test-workspace/native-research/AE-INSTALL.md) 当时保存在 `dist/local-only/NBV-Native-0.8.0-AE-dev/`。统计接口与本机 Achievement Enabler 合为一份替换程序，原版成就规则单独登记。只在原版战局验收成就。大型模组有自己的成就系统时，停用原版成就层，让大型模组自己的规则生效。仍须分别验收大型模组下的统计面板。

当时两次使用了各自独立的测试副本。一次安装、重启读档和性能的后续记录见 [0.8.9 测试结果](nbv-test-workspace/native-research/CURRENT.md)。

## 0.7.0 实时来源 · 历史实验

[下载本地实验包](dist/NBV-Native-Live-0.7.0.zip) · [安装和还原](nbv-test-workspace/native-research/LIVE-INSTALL.md) · [验证记录与边界](nbv-test-workspace/native-research/LIVE.md)

六个分类的 **528 项** 都能点开查看当前生效的来源、每笔正负贡献和合计。打开地图右侧的账本，悬停预览或点击词条。明细随游戏结算更新，列表和「上次统计」在打开或刷新时更新。零合计仍可有来源，旧存档如果隐藏了零值，请切换到「全部词条」。带星号的 50 项保留原版对照入口。

历史版通过一次安装后的两次启动实验。后续比对确认，0.7.0 的输入文件与本机 Achievement Enabler 的替换文件完全一致，当时还有部分扩展内容校验提示。这两次启动不能用于证明纯原版、全 DLC 或 0.8.0 已通过验收。请勿用旧安装器处理新的原版程序。

安装后从同一份游戏直接启动，日常不需要手动运行辅助工具。游戏内现有 528 项能显示新模组带来的来源。其他模组新增的修正类型不会自动进入菜单。

[两笔相抵](nbv-test-workspace/native-research/evidence/live-pair.jpg) · [移除后](nbv-test-workspace/native-research/evidence/live-cleared.jpg) · [第一次正常启动](nbv-test-workspace/native-research/evidence/live-normal1.jpg) · [第二次正常启动](nbv-test-workspace/native-research/evidence/live-normal2.jpg)

## 0.6.0 纯模组实验包

历史实验包 [0.6.0](dist/NBV-Native-Bar-0.6.0.zip) 仅供本地研究，包内没有 EXE 补丁或安装程序。面板读取 528 项国家合计，其中 50 项可以定位到游戏原生提示，其余 478 项只显示合计。没有通用的来源明细读取接口，也不会为其他模组自动增加统计项。

打开账本或点击「刷新」会更新合计、在任顾问、已研科技和科研项目。项目在完成时登记，启用前的旧项目可能缺失。项目奖励的科技也可能出现在已研名单里，同一笔收益只算一次。

点击「原版明细 50」或带星号的词条，把鼠标移到黄框里查看游戏提供的来源。索引包括零值。额外的情报网实验没有放入玩家包。和其他版本分开启用，避免界面和变量相互覆盖。

## 开发与复查

- 在本目录的 `codex/native` 分支开发。修改 [原生实验代码](nbv-test-workspace/native-research/) 和本目录内的界面、图标与格式工具即可。这里的 `nbv-national-buff` 只是构建材料，不能直接安装。
- [顶栏与零合计实验](nbv-test-workspace/native-research/MIRROR.md) · [科技树与科研项目](nbv-test-workspace/native-research/SCIENCE.md) · [早期接口调查](nbv-test-workspace/native-research/README.md) · [游戏画面](nbv-test-workspace/native-research/evidence/m5-plain.jpg)
- `dist/` 保留七个有版本号的实验包。0.7.0 的构建脚本默认将本地候选包写到 `nbv-test-workspace/native-research/runs/live-final/`，不会自动发布。历史运行资料中的路径记录保留当时的值，换目录后请用下面的离线回放核对。

在本目录使用 Python 3.12 运行以下命令。前两条命令离线验证构建内容与保存的实测记录。第三条用 MinGW-w64 的 `as.exe` 和 `gcc.exe` 生成 0.7.0 本地候选包，构建时无需安装游戏。旧版仍可通过 `build_bar.py` 构建。

```powershell
python -B -X utf8 -m unittest discover -s nbv-test-workspace/native-research
python -B -X utf8 nbv-test-workspace/native-research/light/test_light.py
python -B -X utf8 nbv-test-workspace/native-research/package_live.py
```
