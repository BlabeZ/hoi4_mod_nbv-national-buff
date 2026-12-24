# 国家修正统计 · 原生读取实验版

当前实验包为 [0.6.0](dist/NBV-Native-Bar-0.6.0.zip)，仅在本地研究。面板读取 528 项国家合计，其中 50 项可以定位到游戏原生提示，其余 478 项只显示合计。没有通用的来源明细读取接口，也不会为其他模组自动增加统计项。

打开账本或点击「刷新」会更新合计、在任顾问、已研科技和科研项目。项目在完成时登记，启用前的旧项目可能缺失。项目奖励的科技也可能出现在已研名单里，同一笔收益只算一次。

点击「原版明细 50」或带星号的词条，把鼠标移到黄框里查看游戏提供的来源。索引包括零值。额外的情报网实验没有放入玩家包。和其他版本分开启用，避免界面和变量相互覆盖。

## 开发与复查

- 在本目录的 `codex/native` 分支开发。修改 [原生实验代码](nbv-test-workspace/native-research/) 和本目录内的界面、图标与格式工具即可。这里的 `nbv-national-buff` 只是构建材料，不能直接安装。
- [顶栏与零合计实验](nbv-test-workspace/native-research/MIRROR.md) · [科技树与科研项目](nbv-test-workspace/native-research/SCIENCE.md) · [早期接口调查](nbv-test-workspace/native-research/README.md) · [游戏画面](nbv-test-workspace/native-research/evidence/m5-plain.jpg)
- `dist/` 保留六个有版本号的实验包。构建脚本将候选包写到 `nbv-test-workspace/native-research/runs/bar-final/`，不会自动发布。历史运行资料中的路径记录保留当时的值，换目录后请用下面的离线回放核对。

在本目录使用 Python 3.12 运行以下命令。前两条命令离线验证构建内容与保存的实测记录，第三条生成本地候选包。

```powershell
python -B -X utf8 -m unittest discover -s nbv-test-workspace/native-research
python -B -X utf8 nbv-test-workspace/native-research/light/test_light.py
python -B -X utf8 nbv-test-workspace/native-research/build_bar.py
```
