# 国家 BUFF 统计开发工作区

在 GitHub 上，点击下表的分支名查看对应版本。在本机，进入对应子目录开发和测试。根目录所在的 `local/workspaces` 分支只维护导航、本机测试规则和忽略清单。

| 要做的事 | 进入目录 | Git 分支 | 常用入口 |
| --- | --- | --- | --- |
| 维护工坊预设版 0.1.18 | `workshop/` | [`main`](https://github.com/BlabeZ/hoi4_mod_nbv-national-buff/tree/main) | [模组源码](https://github.com/BlabeZ/hoi4_mod_nbv-national-buff/tree/main/nbv-national-buff) |
| 按当前播放集扫描修正来源 | `dynamic/` | [`codex/dynamic-playset`](https://github.com/BlabeZ/hoi4_mod_nbv-national-buff/tree/codex/dynamic-playset) | [扫描工具](https://github.com/BlabeZ/hoi4_mod_nbv-national-buff/tree/codex/dynamic-playset/nbv-national-buff/tools) · [试玩说明](https://github.com/BlabeZ/hoi4_mod_nbv-national-buff/blob/codex/dynamic-playset/nbv-test-workspace/trace-probe/README.md) |
| 研究原生读取版 0.8.9 | `native/` | [`codex/native`](https://github.com/BlabeZ/hoi4_mod_nbv-national-buff/tree/codex/native) | [实验源码](https://github.com/BlabeZ/hoi4_mod_nbv-national-buff/tree/codex/native/nbv-test-workspace/native-research) · [实测记录](https://github.com/BlabeZ/hoi4_mod_nbv-national-buff/blob/codex/native/nbv-test-workspace/native-research/CURRENT.md) |

三个工作区各有自己的文件、暂存区和打包目录。它们共用本机 Git 仓库和历史记录。直接修改一个版本的文件，不会同步修改另两个版本。需要复用修复时，单独移植并分别验证。原生版只保留构建和研究所需的材料，整条合并回其他分支会移除那些分支需要的文件。

## 在新目录中还原三个工作区

安装 Git 和 Git LFS 后，在项目的上级目录运行以下命令。Git 工作树让同一仓库的三个分支同时放在各自的目录里。已有这三个目录的工作区可直接跳过本节。

```powershell
git lfs install
git clone --branch local/workspaces https://github.com/BlabeZ/hoi4_mod_nbv-national-buff.git nbv
cd nbv
git worktree add --track -b main workshop origin/main
git worktree add --track -b codex/dynamic-playset dynamic origin/codex/dynamic-playset
git worktree add --track -b codex/native native origin/codex/native
git worktree list
```

## 开发和发布

- 只有 `workshop` 维护工坊条目 `3826858105`。该版本的上传入口是 `workshop/open-workshop-upload.cmd`。其他两个目录没有此入口。
- 动态版从 `dynamic/preview-playset-sources.cmd` 进入。分离时，`dynamic/dist` 里的已提交便携包比本地源码旧了五个脚本。本机另行生成的核对包已通过 383 个文件的比对。请勿发布按个人播放集生成的补丁。
- 原生版的[七个历史实验包](https://github.com/BlabeZ/hoi4_mod_nbv-national-buff/tree/codex/native/dist)和研究脚本只在 `native` 中维护。0.8.9 的源码和实测记录在仓库中，含游戏程序的整包只保存在本机。`native/nbv-national-buff` 只存放本版需要的构建材料。
- 版本之间有同名的游戏界面和脚本，实机测试时一次只启用一个版本。用独立副本和资料目录，遵循 [本机测试规则](AGENTS.md)。

## 本机文件

在 `D:\projects\hoi4_mod\1` 运行以下命令即可分别查看状态。

```powershell
git worktree list
git -C workshop status --short --branch
git -C dynamic status --short --branch
git -C native status --short --branch
```

根目录的 Git 状态只反映导航文件。三个子目录由 Git 工作树管理，直接搬走目录会使 Git 记录中的路径失效。共用的 `.git` 保存在根目录。

动态版采用 Git 的稀疏检出功能，在这个目录里隐藏了与工坊版完全一致的 15 个历史压缩包和 1 份旧清单。原件可在[工坊版归档](https://github.com/BlabeZ/hoi4_mod_nbv-national-buff/tree/main/dist)查阅。这个设置仅在本机的 `dynamic` 生效，重新克隆分支时仍会看到历史包。

本机离线测试使用 `C:\Users\1\AppData\Local\Programs\Python\Python312\python.exe`。默认的 `python` 指向 3.9，运行原生版测试时请指定 3.12。

分离前的原始文件和历史运行资料保存在本机的 `.workspace-backup/before-split/original/`，核对清单位于 `.workspace-backup/before-split/source-manifest.json`。备份不随仓库分发。原先文档、旧测试脚本和实测记录中的绝对路径可能指向分离前的目录，开发时以本页列出的新路径为准。
