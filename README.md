# 国家 BUFF 统计开发工作区

这里是三个版本的本机入口。选好版本后，直接在对应子目录打开工程、改代码、运行检查和查看 Git 状态。根目录只维护这份导航和本机测试规则。

| 要做的事 | 进入目录 | Git 分支 | 常用入口 |
| --- | --- | --- | --- |
| 维护工坊预置版 0.1.18 | [workshop](workshop/) | `main` | [模组源码](workshop/nbv-national-buff/) · [说明](workshop/README.md) |
| 开发按播放集扫描的版本 | [dynamic](dynamic/) | `codex/dynamic-playset` | [扫描工具](dynamic/nbv-national-buff/tools/) · [试玩说明](dynamic/nbv-test-workspace/trace-probe/README.md) |
| 研究无需预置来源库的版本 | [native](native/) | `codex/native` | [实验源码](native/nbv-test-workspace/native-research/) · [0.6.0 说明](native/README.md) |

三个工作区各有自己的文件、暂存区和打包目录。它们共用本机 Git 仓库和历史记录。直接修改一个版本的文件，不会同步修改另两个版本。需要复用修复时，单独移植并分别验证。原生版只保留构建和研究所需的材料，整条合并回其他分支会移除那些分支需要的文件。

## 开发和发布

- 只有 `workshop` 维护工坊条目 `3826858105`。该版本的上传入口是 `workshop/open-workshop-upload.cmd`。其他两个目录没有此入口。
- 动态版改从 `dynamic/preview-playset-sources.cmd` 进入。分离时，`dynamic/dist` 里的已提交便携包比本地源码旧了五个脚本。按本地源码生成的 [核对包](dynamic/nbv-test-workspace/trace-probe/runs/workspace-check/NBV-Playset-Preview-Windows.zip) 已通过 383 个文件的比对。请勿发布按个人播放集生成的补丁。
- 原生版的 [六个实验包](native/dist/) 和研究脚本只在 `native` 中维护。`native/nbv-national-buff` 只存放本版需要的构建材料。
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

动态版采用 Git 的稀疏检出功能，在这个目录里隐藏了与工坊版完全一致的 15 个历史压缩包和 1 份旧清单。原件可在 [工坊版归档](workshop/dist/) 查阅。这个设置仅在本机的 `dynamic` 生效，重新克隆分支时仍会看到历史包。

本机离线测试使用 `C:\Users\1\AppData\Local\Programs\Python\Python312\python.exe`。默认的 `python` 指向 3.9，运行原生版测试时请指定 3.12。

分离前的原始文件和历史运行资料保存在 [本机备份](.workspace-backup/before-split/original/)，核对清单位于 `.workspace-backup/before-split/source-manifest.json`。备份不参与开发或打包。原先文档、旧测试脚本和实测记录中的绝对路径可能指向分离前的目录，开发时以本页列出的新路径为准。
