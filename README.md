# 国家 BUFF 统计 UI · 工坊预设版

[GitHub 仓库](https://github.com/BlabeZ/hoi4_mod_nbv-national-buff) · [Steam 创意工坊](https://steamcommunity.com/sharedfiles/filedetails/?id=3826858105)

当前本地适配版为 **0.1.18**，对应游戏正式版 **1.20.2.0（1ca0）**。罗马尼亚顾问、民族精神以及暹罗的空军事故加成已按更新后的游戏文件重建。[模组说明](nbv-national-buff/README.md) · [本轮验证](nbv-national-buff/TEST-REPORT.md)

`main` 维护工坊条目 `3826858105`。合计由游戏提供，明细使用模组自带的来源表。订阅后在启动器中启用即可，无需扫描播放集。

## 三个版本

| 版本 | 用途 | 本机目录 |
| --- | --- | --- |
| [工坊预设版 0.1.18](https://github.com/BlabeZ/hoi4_mod_nbv-national-buff/tree/main) | 直接使用预设来源表，维护 Steam 工坊条目 | `workshop/` |
| [动态适配版](https://github.com/BlabeZ/hoi4_mod_nbv-national-buff/tree/codex/dynamic-playset) | 扫描当前播放集，生成对应的修正来源 | `dynamic/` |
| [原生读取实验版 0.8.9](https://github.com/BlabeZ/hoi4_mod_nbv-national-buff/tree/codex/native) | 查看原生读取的开发源码和实测记录，含游戏程序的整包仅保留在本机 | `native/` |

三个版本分别维护。要在同一台电脑上同时开发，请查看[项目结构和工作区还原步骤](https://github.com/BlabeZ/hoi4_mod_nbv-national-buff/tree/local/workspaces)。

### 在本机更新已有工坊条目

先用 `git branch --show-current` 确认在 `main`。Steam 登录原作者账号后，关闭日常 Paradox 启动器，双击项目根目录的 [open-workshop-upload.cmd](open-workshop-upload.cmd)。这个入口从当前源码准备游戏文件，在临时资料目录中登记“国家BUFF统计 UI”。本机游戏安装位置为 `E:\Steam\steamapps\common\Hearts of Iron IV`。

在独立窗口打开“Mod 库 → 上传 MOD”，选择“国家BUFF统计 UI”和“Steam 创意工坊”。确认 Mod ID 为 `3826858105`，核对工坊说明后提交。等上传结束，再关闭启动器，让命令窗口自行退出并清理副本。平时照常从 Steam 启动游戏，日常播放集继续使用订阅版。

工坊版工作区的本机位置为 `D:\projects\hoi4_mod\1\workshop`。仓库包括 `nbv-national-buff/` 模组源码、`hoi4-modding-guide/` 研究资料、`outputs/` 排序文档、`nbv-test-workspace/` 测试脚本和证据、`dist/` 发布包及根目录图片。依赖缓存、隔离游戏运行目录和本机启动器数据库由 `.gitignore` 排除，保留在本机。

大型研究 JSON 与 `dist/` 中的 ZIP 使用 Git LFS。完整获取工作区时，在安装 Git LFS 后执行：

```powershell
git lfs install
git clone https://github.com/BlabeZ/hoi4_mod_nbv-national-buff.git
cd hoi4_mod_nbv-national-buff
git lfs pull
```

模组安装和打包命令从工作区根目录运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\nbv-national-buff\install-local.ps1
python .\nbv-national-buff\tools\package_mod.py
```

本地整理入口：[HOI4 模组制作指南](hoi4-modding-guide/README.md)。

当前模组：[国家 BUFF 统计 UI](nbv-national-buff/README.md)，当前展示 528 项修正，基础注册表保留 559 项；提供右侧独立窗口、六页导航、常用三列／其他四列布局和国家页面记忆。源码目录固定为 `nbv-national-buff`。运行安装脚本后，启动器使用游戏文档 `mod` 目录中的独立副本；启动器重命名会同步改安装副本及外部 `.mod` 名称，不影响项目源码。更新源码后需重新安装。安装、源码和验证边界见模组说明与测试报告。

需求与研究依据：[BUFF 修正清单与统计模组需求](hoi4-modding-guide/buff-statistics-mod/README.md)，包括最终 559 项六类清单、配套 JSON，以及统计取数、刷新与验收要求。

检索与整理日期：2026-10-24。包括中文制作规范、脚本接口、入门示例、专题导航、调试发布流程、来源核验记录，以及可离线检索的 Wiki 正文与 CWTools 规则快照。

本机 Kaiserreich 截图对应的 [中欧同盟 GUI 源码分析](hoi4-modding-guide/07-kaiserreich-mitteleuropa-gui.md)：右侧入口挂载、独立窗口开关、动态列表和议程交互的源码位置及调用链。

[BUFF 数值可视化两版源码分析](hoi4-modding-guide/08-buff-visualization-mods.md)：普通版与 UI 版目录、修正读取方式、指标覆盖和刷新边界，以及政治界面入口与独立统计页面的实现。

[原版修正完整目录与重要词条分析](hoi4-modding-guide/vanilla-modifier-catalog/README.md)：本机原版 4,484 个具体修正键、政治／工业／陆军／海军／空军／情报六类目录、静态源码使用频次，以及结合两种 BUFF 模组的重点候选。可使用[离线检索页](hoi4-modding-guide/vanilla-modifier-catalog/catalog.html)搜索和筛选。

[国家全局 BUFF 二次筛选](hoi4-modding-guide/vanilla-modifier-catalog/global-buff-review/README.md)：按国策／国家民族精神来源、其他全国来源及用户指定候选、不展示项目分为 A／B／C。已按 [2026-10-25 增删要求](hoi4-modding-guide/vanilla-modifier-catalog/global-buff-review/user-revision-2026-10-25.md)修订：隐藏全部无名词条，纳入指定的天气、主义接纳度、设计商国家费用/经费等项目；持续排除州／地方对象与具体单位属性。后续 BUFF UI 词条选择以当前白名单为准。
