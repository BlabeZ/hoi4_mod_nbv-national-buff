# NBV 隔离性能基线

`prepare.py` 只在本目录创建运行快照和独立 profile，不启动游戏，不改启动器、用户存档、生产模组或其他测试证据。每次准备生成唯一 `runs/<时间>-<ID>/`，根 `prepared.json` 指向最新准备结果；每次运行也有自己的完整清单与运行时 SHA-256。

## 准备与启动

```powershell
python D:\projects\hoi4_mod\1\nbv-test-workspace\performance\prepare.py
```

默认冻结当前工作区 NBV 运行时文件，加载 KR、KR 汉化、LKMT、NBV 和测试 addon。需要测试已安装版本时传 `--mod-root 'C:\Users\1\Documents\Paradox Interactive\Hearts of Iron IV\mod\nbv-national-buff'`。`--phase-hours` 可设 6、12、24、48，默认 24。

准备完成后，由现有安全隔离 runner 读取 `prepared.json` 中的 `profile`、`launch_arguments`，仅在确认没有用户游戏进程时临时设置 gameDataPath，并在 finally 中恢复原值。本脚本不提供也不执行这一全局配置变更。

进入 GER 玩家地图后，等待加载稳定，手动按空格解除暂停、设为速度 5。鼠标停在面板外的地图空白处，不悬停任何统计词条，不切页、不主动开关面板。地图应保持前台且窗口尺寸一致。若 KR 的介绍事件弹出，先关闭；任何中途暂停/对话框/失焦都应记录现实时间，避免误算阶段耗时。

## 测量阶段

先运行 1 游戏小时预热，然后隐藏事件依次安排：

1. `closed_before`：面板关闭 24 游戏小时。
2. `open_no_source`：政治页打开 24 游戏小时；七个格子 tooltip 调度函数优先返回原提示的完整名称、最终值，去除来源明细。页面、名称、数值、筛选、原来源数据库都保持加载。
3. `open_full_source`：政治页打开 24 游戏小时；使用原始完整来源 tooltip。
4. `closed_after`：面板再次关闭 24 游戏小时。

最终 `NBV_PERF_END` 写入日志，不自动暂停、不退出游戏。记录完成后手动暂停，再由启动该进程的安全 runner 清理自己的进程。游戏日志位于此次 `profile/logs/game.log`。

可随时只读解析已出现的阶段，不覆盖任何证据：

```powershell
python D:\projects\hoi4_mod\1\nbv-test-workspace\performance\analyze.py
```

可用 `--prepared '<明确运行目录>\prepared.json'` 指定旧运行。输出 JSON，未完成的阶段标为 `complete: false`，真实时钟精度为一秒。

每段开始记录 `NBV_PERF_BOUNDARY`（包含开关面板操作本身），操作完记录 `NBV_PERF_STAGE_READY`。下个 BOUNDARY 减上个 READY 得到该段稳定运行耗时；BOUNDARY 到 READY 是状态切换成本。日志行可能带多层引擎前缀，必须取标记前最后一个真实时钟和游戏日期；分析器已按此处理。消息额外使用引擎支持的 `[?global.date.GetDateString]` 记录日期和小时。每段均要求 `NBV_PERF_PLAYER PASS`，确保 GER 是玩家上下文。事件设置 `hours=24` 在当前引擎日志实际间隔为 23 小时，分析器同时报告计划间隔和从日期计算的真实间隔，不把配置数值当成实测小时。

这一顺序基线用于定位成本，不足以证明最终修复；阶段顺序、每日结算和 KR 开局事件会造成差异，若接近应倒序或重跑。没有来源时仍卡，指向页面重建/可见性/数值刷新等路径；仅完整来源明显慢，支持未悬停 tooltip 仍参与求值的判断。若两个开窗阶段都快，应排查实际用户场景和测试是否渲染了面板。

## 仅手动刷新策略验收

完成生产快照版本构建后运行：

```powershell
python D:\projects\hoi4_mod\1\nbv-test-workspace\performance\manual_snapshot_probe.py
```

独立配置写入 `manual-snapshot/prepared.json`，每次运行另建目录，不改基线 prepared 或任何已有运行。它不覆盖生产 tooltip，启动前冻结当前生产运行时。通过真实 KR/LKMT 来源验证 `.15` 的 `CHI_army_discipline_idea` 与 `GER_The_Shogunate` 的 `.07 → .19 → 0 → 移除` 生命周期；所有 559 项总值在捕获后与引擎一致，随后冻结；六页和筛选来回切换保持快照；显式刷新、关闭后重开才捕获。初次捕获后也展开全部 528 格的名称、值与完整 tooltip。源数组长度应为 100653。

启动后同步断言终点为 `NBV_SNAPSHOT_SYNC_END`。之后保持陆军页打开，并故意改变引擎中两个来源，使实时值与面板快照不同。手动解除暂停、速度 5，鼠标移开，不点击分页/筛选/刷新/关闭；三个定时事件验证全部值、来源 tooltip 和 `nbv_view_revision` 不变。最终标记 `NBV_SNAPSHOT_END`，计划时间约 49 游戏小时，实际以游戏日期为准。runner 应匹配这个终点，不能沿用基线的 `NBV_PERF_END`。

只读验收报告：

```powershell
python D:\projects\hoi4_mod\1\nbv-test-workspace\performance\analyze_manual_snapshot.py
```

尚未走完定时阶段时，报告会明确缺失的阶段。它还验证完整 tooltip 在变更来源后和切页后逐字相同、刷新后变化、走时期间仍逐字相同，以及生产运行时 SHA-256 和相关引擎错误日志。初次启动的多次显式捕获和 528 条日志是验收成本，不应用来衡量日常打开一次面板的耗时。

## 安全清理

不删除测试运行证据。运行结束后先让安全 runner 恢复 gameDataPath 并确认它启动的 HOI4 进程已结束。所有探针、快照、临时配置只在本目录；它们不会加入用户启动器播放集。无需触碰用户 `Documents/Paradox Interactive/Hearts of Iron IV`。将来要删临时运行，仅删除经解析确认位于本目录 `runs/` 下的某个明确运行目录，避免递归作用于用户游戏目录。
