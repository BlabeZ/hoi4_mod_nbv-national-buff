# -*- coding: utf-8 -*-
"""Generate an honest human-readable report from static and engine evidence."""
from pathlib import Path
import json
from build_mod import write, VERSION

ROOT = Path(__file__).resolve().parents[1]


def main():
    data = ROOT / 'tools/data'
    static = json.loads((data / 'static-validation.json').read_text(encoding='utf-8'))
    engine = json.loads((data / 'engine-validation.json').read_text(encoding='utf-8'))
    compatibility_path = data / 'kr-compatibility-validation.json'
    compatibility = json.loads(compatibility_path.read_text(encoding='utf-8')) if compatibility_path.exists() else {}
    adapted_path = data / 'kr-lkmt-source-validation.json'
    adapted = json.loads(adapted_path.read_text(encoding='utf-8')) if adapted_path.exists() else {}
    adapted_pass = adapted.get('mod_version') == VERSION and adapted.get('all_checks_passed')
    formats = json.loads((data / 'modifier-format-bindings.json').read_text(encoding='utf-8'))
    layout = json.loads((data / 'display-layout.json').read_text(encoding='utf-8'))
    display_count = layout['record_count']
    special_checks = engine.get('special_source_checks', {})
    def special_result(group):
        checks = special_checks.get(group, [])
        return str(sum(check['passed'] for check in checks)) + '/' + str(len(checks))
    assert engine['completed'], 'Do not present an incomplete run as the final report.'
    assertions = engine['assertions']
    filter_tests = engine.get('filter_checks', [])
    engine_version = engine.get('mod_version', '0.1.1')
    scope_note = ('静态检查与隔离引擎加载均针对 ' + VERSION + '。引擎测试验证脚本、资源加载和文本分发，不能代替拖动、滚轮或滑块操作的画面验收。'
                  if engine_version == VERSION else
                  '当前静态检查针对 ' + VERSION + '；下表引擎日志来自 ' + engine_version + '，不能当作新版界面已完成引擎或鼠标验证。')
    lines = ['# 测试与未完成验收项', '', '日期：2026-10-25。模组：' + VERSION + '。游戏：HOI4 1.19.3.0。此报告将脚本、读数和视觉交互分开记录。', '',
             scope_note, '',
             '0.1.13 接入 KR 1.7、KR 中文包 1.7CN 与 LKMT 内容拓展 v12.4。按实际文件层级和 replace_path 生成两套来源，使用安全的全局数据库成员检测选择来源，并对全部来源叶和分组延迟解析查询。KR 56,341 条候选覆盖当前页面 439/528 项；KR＋LKMT 58,360 条覆盖 442/528 项。覆盖指存在候选来源，不等于全部贡献均可拆分。当前两套来源引擎回归：' + ('通过。' if adapted_pass else '尚未取得当前版本完整通过报告。'), '',
             '适配回归分别在真实 GER 和 CHI 国家事件 ROOT 中检查六页各 528 个单元格及完整悬停文本，核对共享精神 +15%、同名精神的 KR +15%／LKMT +20%、LKMT 独有精神 +10%，以及动态精神 +7%→+19%、清零和移除。失效来源为空，完整提示中的有效来源只出现一次。动态变量已变而引擎缓存未更新时，实测明细 +19%、合计 +7%；生产模组不强制重算。国家事件上下文检查不能当作实际玩家 tag 切换的鼠标验收。', '',
             '生成器只读取上游文件。LKMT 的 CHI decisions (Left Kuomintang).txt 有多余闭合，无法解析的活动决议被排除；has_country_leader 查询不再被误识别为修改领袖特质，避免无关解析失败将全部顾问排除。上游已存在的错误按原文件保留，测试另行核对本模组和测试脚本没有新增相关报错。新增模组文件需要重新生成并重启；不支持在运行中的游戏即时扫描文件，也不自动扩展用户选择的 528 项。', '',
             '历史 0.1.12 修复 KR 同启时原版来源 ID 查询导致的崩溃，当时只保留合计。旧版崩溃与原播放集回归保存在 kr-compatibility-validation.json，不替代本版 KR／LKMT 来源回归。', '',
             '启动器重命名修复：源码及 ZIP 顶层目录保留 nbv-national-buff，安装器将运行文件部署到游戏文档 mod 目录，使安装目录与外部 .mod 同级。已核对 Launcher 2026.13 的 renameV0Mod：先改目录再改同级 .mod，第二步失败不会回滚。新安装器识别重命名后的部署标记并保留显示名、注册文件名、封面和工坊 ID。7 组隔离安装测试通过，包含按实际文件操作顺序模拟重命名后再次更新、冲突拒绝和路径保护；没有实际点击启动器重命名按钮。', '',
             '已完成本机部署并重启启动器：数据库读取到新的游戏文档安装路径，状态为 ready_to_play，原有模组 ID 和两个播放集关联保留。354 个游戏内容文件与原发布包和安装副本逐字节一致；此次只调整安装流程，未重新启动游戏。此前的路径修复未覆盖启动器重命名流程，本段取代原有“修改显示名不影响目录”的说明。', '',
             '0.1.11 按用户要求新增 8 个独立修正键，并将已有空军经验增长百分比移至其他修正。9 项均位于对应页面的其他区末尾，采用四列。当前 528 项（常用 176、其他 352）；其余词条相对顺序与页面分组不变。明确名称只用于显示，不更改数值、图标或来源定义。', '',
             '0.1.10 在工业“其他修正”新增 global_building_slots（地区最大工厂数（固定值）），使用原版整数格式；其他 519 项的分类、分组及顺序不变。明确别名在去重前解析，同一修正键只保留首次位置。静态核对及隔离引擎逐格检查覆盖新的 520 项，基础读取仍为 559 项。该验证不等于已逐项验证其他同名键的玩法公式。', '',
             '0.1.9 调整右侧入口图标居中，并加入已知布局的构建时占位避让。当前登记占位下仍保持 y=-202，KR 间隔为 10 个 GUI 单位；无需启动脚本。不支持运行时读取未知控件边界，也不适配 TNO 及其子模组。本轮没有启动其他大型模组进行合用画面验收。', '',
             '## 已执行的检查', '',
             '| 检查 | 结果 |', '|---|---|',
             '| 静态结构、绑定与资源链 | ' + str(static['检查数'] - static['失败数']) + '/' + str(static['检查数']) + ' 通过 |',
             '| 首次政治页、六页数量、关闭后页面记忆 | ' + str(sum(v == 'PASS' for v in assertions.values())) + '/' + str(len(assertions)) + ' 引擎脚本断言通过 |',
             '| 已知增量读取 | ' + str(engine['verified_read_count']) + '/559 通过 |',
             '| 六页零值筛选数量 | ' + str(sum(t['passed'] for t in filter_tests)) + '/6 通过 |',
             '| 名称及数值动态本地化分发 | ' + str(engine.get('dispatch_count', 0)) + '/559，' + ('通过' if engine.get('dispatch_passed') else '未通过') + ' |',
             '| 单元格中的数据图标与完整名称 | ' + str(engine.get('icon_cell_verified_count', 0)) + '/' + str(display_count) + ' 通过 |',
             '| 通用分发中的数据图标与完整名称 | ' + str(engine.get('icon_dispatch_verified_count', 0)) + '/559 通过 |',
             '| 新版三列／四列实际单元格分发 | ' + str(engine.get('new_layout_count', 0)) + '/' + str(display_count) + '，' + ('通过' if engine.get('new_layout_passed') else '未通过') + ' |',
             '| 引擎加载的页面顺序与当前 Markdown 展示名单 | ' + ('通过' if engine.get('display_layout_provenance_passed') else '未通过') + ' |',
             '| 四个来源移除／恢复及贡献差值 | ' + ('4/4 通过' if engine.get('source_passed') else '未通过，详见引擎报告') + ' |',
             '| 四个悬停文本中的来源、名称与数值 | ' + ('4/4 通过' if engine.get('tooltip_passed') else '未通过，详见引擎报告') + ' |',
             '| 非零来源精度与单行来源名 | ' + str(sum(t['passed'] for t in engine.get('source_presentation_checks', []))) + '/2 通过 |',
             '| 新增来源生命周期与显示贡献 | ' + str(sum(t['passed'] for t in engine.get('expanded_source_checks', []))) + '/' + str(len(engine.get('expanded_source_checks', []))) + ' 通过 |',
             '| 阵营领袖／成员来源生命周期 | ' + str(sum(t['passed'] for t in engine.get('faction_source_checks', []))) + '/' + str(len(engine.get('faction_source_checks', []))) + ' 通过 |',
             '| 阵营领袖政体修正的接收范围 | ' + str(sum(t['passed'] for t in engine.get('faction_ideology_source_checks', []))) + '/' + str(len(engine.get('faction_ideology_source_checks', []))) + ' 阶段通过 |',
             '| 原版百分点格式（15、-15、0.5） | ' + str(sum(t['passed'] for t in engine.get('percentage_point_checks', []))) + '/3 通过 |',
             '| 动态精神逐绑定来源与完整提示 | ' + str(engine.get('dynamic_scan_passed_count', 0)) + '/' + str(engine.get('dynamic_scan_binding_count', 0)) + ' 通过 |',
             '| 多国动态精神生命周期 | ' + str(sum(t['passed'] for t in engine.get('dynamic_lifecycle_checks', []))) + '/' + str(len(engine.get('dynamic_lifecycle_checks', []))) + ' 阶段通过 |',
             '| 条件动态精神与错误国家负向检查 | ' + str(sum(t['passed'] for t in engine.get('dynamic_conditional_checks', []))) + '/' + str(len(engine.get('dynamic_conditional_checks', []))) + ' 阶段通过 |',
             '| 德国梅福券原始开局状态 | ' + ('通过' if engine.get('dynamic_native_baseline', {}).get('passed') else '未通过') + ' |',
             '| 领袖姓名／特质／数值格式 | ' + ('通过' if engine.get('leader_name_check', {}).get('passed') else '未通过') + ' |',
             '| 苏联原生精神移除／恢复及合计、来源、完整悬停 | ' + special_result('sov') + ' 通过 |',
             '| 苏联精神在德国上下文不显示 | ' + special_result('sov_wrong_root') + ' 通过 |',
             '| 奇观来源持续省略、国会大厦实际合计变化 | ' + special_result('landmark_unavailable') + ' 阶段通过 |',
             '| 稳定度／战争支持度原版分段来源 | ' + special_result('status_curves') + ' 通过 |',
             '| 和平来源失效／恢复 | ' + special_result('peace') + ' 通过 |',
             '| 本模组引擎错误／动态 token 警告 | ' + str(len(engine['nbv_errors'])) + ' 条 |', '',
             '引擎测试使用独立测试目录，在 1936 德国自动触发测试事件。正式模组没有 on_startup 测试事件或注入精神。测试附加模组不进入安装描述符和发布包。', '',
             '0.1.8 修复三个原版民族精神文件和一个潜艇学说文件在 EOF 缺少闭合时造成的整文件遗漏。仅对已核对的文件哈希在内存恢复，不修改原版文件。民族精神来源新增 755 条，顾问补回 12 条、潜艇学说补回 9 条。新增探针在独立 SOV 国家事件里验证真实原生精神；政治点数差值同时考虑移除精神引起的稳定度间接变化。两例八个修正键的国家合计读取路径未改，原生、移除、恢复三阶段确认合计与新增来源一致；本次修复的是悬停来源。新增绑定并未逐条完成引擎生命周期测试。', '',
             '原版九张来源表共 31803 条候选绑定，覆盖完整注册表 545/559 个键；当前 528 项展示名单有 514 个键、28931 条候选贡献。KR／LKMT 使用独立扫描表，不与原版叠加。0.1.8 接入的 15 条国家状态绑定通过稳定度／战争支持度分段与和平状态测试。分段输入采用当前有效的 has_stability／has_war_support，在 0、25%、50%、75%、100% 五点核对来源值与国家合计差；测试国的政党稳定度加成只在隔离测试中控制。和平解密来源另核对开战及和平恢复。', '',
             '奇观的 26 条国家效果候选全部未接入生产来源。前三轮测试发现，建筑动态变量、州级完好建筑条件以及国家受损建筑条件均不能可靠判断省级奇观的具体损坏状态；曾出现奇观已损坏、实际加成失效而来源仍显示 +5% 的反例。候选及否证原因保留在 special-source-bindings.json，不能把“国家无受损建筑”作为完好保证。', '',
             '最终 landmark_unavailable 组验证国会大厦完好、损坏、移除、恢复等阶段始终不输出奇观来源，同时核对其实际稳定度合计增减 0.05。此组通过表示来源省略与合计读数正确，不表示奇观来源已接入，也不代表其他奇观逐座经过验证。舰队荣耀、沉没惩罚、沿岸保护没有找到可确认实时状态的公开脚本查询，仍不输出推测来源。沿岸保护是否进入 modifier@stability_factor 尚未单独实测，未把这些缺口当作已修复。', '',
             '0.1.7 按用户 Markdown 选择并重排 519 个显示词条：忽略 111 个空条目，删除 16 次重复出现，只保留首次位置；用户确认粘连的情报行拆为两条。基础 559 个稳定 ID、数值格式和来源定义保留，未入选的 40 个 ID 不进入实时或后备 GUI 数组。静态核对全部显示顺序，隔离引擎核对每个实际单元格，并继续执行 559 项基础读数及来源回归。', '',
             '0.1.6 将 Modifier Icons 汉化版的图标接入全部 559 项名称与悬停标题。静态检查核对独立精灵、DDS 路径、哈希、帧数和名称框容纳尺寸；引擎日志逐项比对图标标记及原名称，原有读数与来源检查继续执行。该证据不等于游戏截图中已目视确认图标位置或透明边缘。', '',
             '读数测试先记录国家值，再添加国家精神，向每个待测键注入已知的 +0.125。552 项在组合注入中匹配；另外 7 项因稳定度／战争支持度等联动改用逐项注入后匹配。删除测试精神后，通过相同的动态本地化分发器读取名称与数值，再检查六页非零项目数量。', '',
             '**这证明这些键能读取国家修正并反映已知变化；不证明所有来源、颜色方向、舍入方式或窗口像素已经验收。** `runtime_read_validated=true` 仅指此处的国家修正读取测试。研究目录中的 false 是制作前快照，格式表中的 runtime_validated=false 仍表示格式未经过视觉核验。', '',
             '0.1.1 另外对统一列表的 559 个实际单元格逐一核对页、区、行、列、ID、名称与数值；静态模型覆盖 1018 组高低区数量边界。来源样本为苦涩的失败者、有限征兵、有限出口和元首：检查来源移除后行消失、恢复后行出现，以及国家合计差值。领袖测试在测试事件内显式重算缓存，正式模组不强制重算游戏修正。来源表全部候选没有逐一运行验证，4 个样例通过不能等同于 15972 条来源全覆盖。', '',
             '0.1.3 扩展来源测试包含顾问任职／特质移除／恢复／解聘、同人不同职位隔离、科技、主学说、子学说阶段、锁定奖励、轨道里程碑、固定动态修正和活动决议。核对国家数值增量、来源行实际打印的数值、完整词条提示包含来源，以及失效后来源隐藏。每阶段明细保存在引擎报告 expanded_source_checks；候选来源并未逐一运行验证。', '',
             '0.1.4 新增变量动态民族精神、政体，以及阵营章程和宗旨来源。动态民族精神测试覆盖当前输入变化、零值、极小值、移除与恢复；政体测试覆盖显式修正、隐藏修正和原生百分点格式。阵营探针分别在领袖与成员国家上下文读取来源，并依据原版进度计算当前贡献。阶段记录见 expanded_source_checks 和 faction_source_checks。', '',
             '0.1.5 修复原版匿名对象列表的解析：此前五个文件的 optional_assets 列表会导致整个文件解析失败，苏联、日本等国的动态精神因此被误判为无法确认作用域。另接入当前国家上下文可核实的启用条件与原版动态名称。新增测试逐绑定检查来源函数和实际完整悬停文本，防止只验证叶子函数而遗漏分组输出；跳过的条件或外部输入单独保存在 dynamic_scan_excluded，不计作通过。解析器另有六条回归用例。', '',
             '领袖来源改用当前 ROOT.GetLeader 显示姓名，测试明确核对“领袖名：元首：数值”。其他类型不增加类别前缀。', '',
             '变量动态来源读取原版当前输入变量，不是引擎缓存的逐来源贡献。测试中把德国补给消耗输入从 0.15 改为 0.20 而不重算缓存，来源行显示 +20.0%，合计仍为 +15.0%；这明确复现了游戏日更前的短暂不同步。国家合计仍由 ROOT.modifier@ 读取。正式模组不强制更新动态修正缓存，无法核实的来源及差额保持隐藏。测试覆盖原始值 0.00001 显示 +0.001%；低于当前显示精度的值仍会省略。', '',
             '首次 0.1.1 引擎运行发现超长的候选来源文本会遗漏后段来源，已改为每层最多 8 个分支、只展开含有效来源的分组；最终结果以本报告引用的最新日志为准。普通来源显示修正名和数值；领袖来源增加实际领袖姓名，不添加类别前缀、残差、未知来源或零值行。', '',
             '错误日志还存在本机启动时已有的 DLC checksum 提示，未将其算成本模组错误。首次试跑发现的网格 `UPPER_LEFT` 大小写及测试附加模组 BOM 问题已修复；120 个动态修正 token 和 94 个科技来源查询 token 已按引擎提示注册。', '',
             '科技撤销样例中，直接 has_tech 查询仍为真，但 researched_techs 数组已正确移除该项；生产条件同时检查两者，来源行已随实际贡献一起隐藏。顾问 token 查询采用有条件求值，避免尚未创建的角色触发无效 idea 查询。', '',
             '## 尚未通过的验收', '',
             '| 项目 | 当前实际情况 |', '|---|---|',
             '| 鼠标交互与画面 | 尚未执行自动鼠标点击或截图验收；需要实测入口命中、六页高亮、拖动、Esc、长文字及不同 GUI 缩放 |',
             '| 公共滚动区域 | 用户已验证 0.1.1 无堆叠但不能滚动且溢出。0.1.2 补齐有背景的裁剪视口、常显滚动条及主窗裁剪；仍需重启后检查滑块、滚轮和最低一行 |',
             '| 标题拖动 | 0.1.2 按原版和 KR 改为根级透明标题装饰与文字，关闭按钮保持独立；实际鼠标拖动待验收 |',
             '| tag 切换 | player_context 绑定当前国家；开关／页码按国家记忆。切到未打开过窗口的国家时窗口关闭，需再次打开；跨 tag 维持原窗口开启尚未实现，也未执行实际 tag 命令交互测试 |',
             '| 联机及大型模组兼容 | KR／LKMT 来源已接入，检查见来源回归报告；未执行多客户端、KX／KXX、EAW、PB 来源回归或当前版本鼠标画面验收。动态 token 注册不等同于联机保证 |',
             '| 奇观、舰队荣耀及沿岸保护来源 | 奇观健康度查询已出现反例，26 条候选不接入；舰队及沿岸来源缺少已验证查询；沿岸保护是否进入稳定度 modifier 合计尚未单独实测 |',
             '| 单位与配色 | 373 项精确原版依据、179 项同族或旧模组推断；下列 7 项仍有未决部分 |', '',
             '| 名称 | 键 | 当前格式 |', '|---|---|---|']
    lines += ['| ' + r['name'] + ' | `' + r['key'] + '` | `' + r['format_code'] + '` |' for r in formats['records'] if r['confidence'] == 'unresolved']
    lines += ['', '## 证据文件', '',
              '- [静态报告](tools/data/static-validation.json)：完整检查明细。',
              '- [引擎报告](tools/data/engine-validation.json)：559 项注入前后读数、差值、断言及日志 SHA-256。',
              '- [KR 兼容性报告](tools/data/kr-compatibility-validation.json)：旧版同地址崩溃复现、新版六页及 528 个悬停文本、原播放集检查。',
              '- [KR／LKMT 来源回归](tools/data/kr-lkmt-source-validation.json)：实际加载模组、两个国家的完整分发、来源生命周期、缓存边界及测试文件哈希。',
              '- [格式依据](tools/data/modifier-format-bindings.json)：逐项原版位置、格式和推断说明。',
              '- [图标依据](tools/data/modifier-icon-bindings.json)：559 项图标选择、资源路径与素材哈希。',
              '- [展示顺序](tools/data/display-layout.json)：当前页面词条、分组、顺序及去重记录；输入见同目录 display-order.md。',
              '- [特殊来源与排除证据](tools/data/special-source-bindings.json)：15 条状态绑定及未接入的奇观、舰队和沿岸来源。',
              '- [源码移植说明](REFERENCE-AND-PORTING.md)：两版 BUFF、KR、TNO 和 Modifier Icons 的实际参考关系。', '',
              '原始日志和测试附加模组保存在项目外层 `nbv-test-workspace`。测试启动过程中暂时调整了安装目录 `launcher-settings.json` 的 gameDataPath，因为本机该项覆盖 -userdir 参数；交付前按原文件 SHA-256 恢复，恢复记录见 `tools/data/delivery-audit.json`。', '']
    write(ROOT / 'TEST-REPORT.md', '\n'.join(lines))
    print('Wrote TEST-REPORT.md')


if __name__ == '__main__':
    main()
