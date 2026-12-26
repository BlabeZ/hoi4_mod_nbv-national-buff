"""Run the index in a disposable profile, including a net-zero example."""
import argparse
import json
from build_guide import OUTPUT, MOD
from probe_tokens import prepare, put, BASE


def setup(name):
    meta = prepare(name,OUTPUT/MOD)
    root = BASE/"runs"/name/"fixture"
    put(root/"common/ideas/nbg_control.txt","""ideas = { country = { nbt_zero = {
 picture = generic_army_support allowed = { always = yes }
 modifier = { supply_consumption_factor = -0.15 }
} } }
""")
    put(root/"localisation/simp_chinese/nbt_l_simp_chinese.yml",
        'l_simp_chinese:\n nbt_zero:0 "抵消对照"\n',True)
    # Loop over the actual row offsets. Rows that contain headings should never pin.
    script = """add_ideas = nbt_zero
nbv_refresh = yes
nbg_index = yes
nbv_refresh = yes
log = "NBT_INDEX items=[?nbv_high_entries_cache^num] rows=[?nbn_rows^num] sample=[?nbv_snapshot_total_210|5]"
for_each_loop = { array = nbn_rows value = nbv_row_id
"""
    for i in (1,2,3):
        script+=f"""if = {{
 limit = {{ nbv_resolve_high_{i} = yes nbq_mapped = yes }}
 nbq_pin = yes
 log = "NBT_PIN [?nbq_metric] [?nbg_panel] [?nbg_x] [?nbg_y]"
 nbq_return = yes
}}
"""
    script+="""}
nbv_select_page_3 = yes
log = "NBT_BACK [?nbn_list] [?nbv_page] [?nbv_snapshot_total_210|5]"
nbg_index = yes
"""
    path=root/"events/nbr.txt"
    needle=f'log = "{meta["marker"]}"'
    put(path,path.read_text(encoding="utf-8-sig").replace(needle,script+needle))
    return meta


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("name")
    m=setup(p.parse_args().name)
    print(json.dumps({k:m[k] for k in ("profile","marker")}))
