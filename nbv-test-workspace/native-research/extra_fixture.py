"""Seven-page samples for the disposable German single-player lab only.

In declaration order, pages 1–5 each have three entries (two nonzero),
intelligence has three zeros and Other has 101 entries (001, 002, 101
nonzero). The source pair cancels on 601. 801 must never appear.
"""
import re
from typing import NamedTuple

import release_target as target
from live_image import require

FOLDER = "nbv-extra-ui"
NAME = "NBV Extra UI Check"
MARKER = "NBV_EXTRA_UI GER ready"


def baseline():
    """Read the unfiltered built-in catalogue without registering any modifiers."""
    steps = ['set_variable = { nbx_kind = 0 }']
    for page in range(61):
        steps.append(f'set_variable = {{ nbx_page = {page} }}')
        for i in range(10):
            steps.append(f'log = "NBV_STOCK {page} {i} <[?ROOT.NBVXCode{i}]>"')
    steps.extend(['set_variable = { nbx_page = 0 }',
                  'log = "NBV_STOCK_DONE [?ROOT.NBVXCode0]"'])
    return {
        "descriptor.mod": f'name="NBV Stock Check"\nversion="1.0"\nsupported_version="{target.VERSION}"\n',
        "common/on_actions/nbtest_stock.txt":
            'on_actions = { on_startup = { effect = { every_country = { limit = { is_ai = no }\n'
            + '\n'.join(steps) + '\n} } } }\n',
    }


class Sample(NamedTuple):
    key: str
    label: str
    categories: str
    plus: int = 0
    minus: int = 0


# IDs encode expected row order, independent of the classifier under test.
SAMPLES = (
    Sample("101", "政治", "politics", 11),
    Sample("102", "自治", "autonomy", 0, -12),
    Sample("103", "流亡政府", "government_in_exile"),
    Sample("201", "战时生产", "war_production", 21),
    Sample("202_industry_production", "工业生产", "country", 0, -22),
    Sample("203_GDP", "经济", "country"),
    Sample("301_factory", "陆军编制", "army", 31),
    Sample("302_infantry", "步兵", "country", 0, -32),
    Sample("303_artillery", "火炮", "country"),
    Sample("401", "海军", "naval", 41),
    Sample("402_fleet", "舰队", "country", 0, -42),
    Sample("403_dockyard", "船坞", "country"),
    Sample("501", "空军", "air", 51),
    Sample("502_aircraft", "飞机", "country", 0, -52),
    Sample("503_aviation", "航空", "country"),
    Sample("601", "情报相抵", "intelligence_agency", 6, -6),
    Sample("602_operative", "特工", "country"),
    Sample("603_spy", "间谍", "country"),
    Sample("701", "其他 001 未分类", "country", 71),
    Sample("702_naval_industry", "其他 002 混合词", "country", 0, -72),
    Sample("703", "其他 003 多领域", "army air"),
    *(Sample(f"704_{n:03}", f"其他 {n:03}", "country") for n in range(4, 101)),
    Sample("705", "其他 101 末项", "country", 73),
    Sample("801", "不应显示的地区项", "state"),
)


def check_log(log):
    """Match each registered test key against its independent expected page."""
    require(log.count(MARKER) == 1, "Missing or repeated German test campaign")
    groups = re.findall(r"NBV_GROUP (all|active) (\d) count=([\d.]+) rows=([\d.]+)", log)
    items = re.findall(r"NBV_ITEM (all|active) (\d) (\w+) (\w+)", log)
    require(len(groups) == 14 and log.count("NBV_ITEM ") == len(items), "Incomplete query log")
    counts = {}
    for mode in ("all", "active"):
        counts[mode] = []
        for page in range(1, 8):
            expected = ["nbtest_"+s.key for s in SAMPLES
                        if int(s.key[0]) == page and (mode == "all" or s.plus+s.minus)]
            actual = [(x,y) for a,b,x,y in items if a == mode and b == str(page)]
            numbers = [(float(n), float(rows)) for a,b,n,rows in groups if a == mode and b == str(page)]
            require(actual == [(k,k) for k in expected] and len(numbers) == 1
                    and numbers[0][0] == len(expected), f"Unexpected entries on {mode} page {page}")
            if page == 7:
                require(numbers[0][1] == (len(expected)+2)//3, "Wrong count of Other rows")
            counts[mode].append(len(expected))
    return counts


def payload():
    """Produce script text only. The lab owns the private paths and exclusive writes."""
    labels = ['l_simp_chinese:', ' nbtest_plus:0 "测试加成"', ' nbtest_minus:0 "测试减益"']
    definitions, keys = [], []
    for sample in SAMPLES:
        key = "nbtest_" + sample.key
        keys.append(key)
        fields = " ".join("category = " + c for c in sample.categories.split())
        definitions.append(f"{key} = {{ color_type = good value_type = percentage {fields} }}")
        labels.append(f' {key}:0 "{sample.label}"')
    ideas = ["ideas = { hidden_ideas = {"]
    for source in ("plus", "minus"):
        ideas.append(f" nbtest_{source} = {{ allowed = {{ always = yes }} modifier = {{")
        for key, sample in zip(keys, SAMPLES, strict=True):
            amount = getattr(sample, source)
            if amount:
                ideas.append(f"  {key} = {amount/100:.2f}")
        ideas.append(" } }")
    ideas.append("} }")
    checks = ["nbv_open = yes"]
    for mode in ("all", "active"):
        if mode == "active":
            checks.append("nbv_toggle_zero_filter = yes")
        for i in range(1, 8):
            checks += [f"nbv_select_page_{i} = yes",
                       f'log = "NBV_GROUP {mode} {i} count=[?nbx_visible^num] rows=[?nbn_rows^num] cursor=[?nbx_seek]"',
                       'for_each_loop = { array = nbx_visible value = nbx_entry '
                       'set_variable = { nbx_pick = nbx_entry } set_temp_variable = { nbx_item = nbx_entry } '
                       f'log = "NBV_ITEM {mode} {i} [?ROOT.NBVXCodeX] [?ROOT.NBVXCodeR]" }}']
    checks += ["nbv_toggle_zero_filter = yes", "nbv_select_page_1 = yes", "nbv_close = yes"]
    start = f"""on_actions = {{
 on_startup = {{
  effect = {{
   GER = {{
    if = {{
     limit = {{ is_ai = no }}
     add_timed_idea = {{ idea = nbtest_plus days = 30 }}
     add_timed_idea = {{ idea = nbtest_minus days = 30 }}
     if = {{
      limit = {{ has_idea = nbtest_plus has_idea = nbtest_minus }}
      log = "{MARKER}"
      {chr(10).join(checks)}
     }}
    }}
   }}
  }}
 }}
}}
"""
    return {
        "descriptor.mod": f'name="{NAME}"\nversion="1.0"\nsupported_version="{target.VERSION}"\n',
        "common/modifier_definitions/nbtest_extra.txt": "\n".join(definitions) + "\n",
        "common/synchronized_dynamic_tokens/nbtest_extra.txt": "\n".join(keys) + "\n",
        "common/ideas/nbtest_extra.txt": "\n".join(ideas) + "\n",
        "common/on_actions/nbtest_extra.txt": start,
        "localisation/simp_chinese/nbtest_extra_l_simp_chinese.yml": "\ufeff" + "\n".join(labels) + "\n",
    }
