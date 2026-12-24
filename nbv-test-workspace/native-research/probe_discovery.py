"""Single-player load-order lab. Never writes into the installation or daily profile."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from build_guide import OUTPUT, MOD
from probe import BASE, prepare, put

LOW, HIGH = "nbd_range_first", "nbd_range_last"
RANGE = """set_temp_variable = { nbd_lo = token:nbd_range_first }
set_temp_variable = { nbd_hi = token:nbd_range_last }
set_temp_variable = { nbd_span = nbd_hi }
subtract_from_temp_variable = { nbd_span = nbd_lo }
log = "NBD_RANGE [?nbd_lo|0] [?nbd_hi|0] [?nbd_span|0]"
"""
# Read names only. Page the loop so it stays under the game's iteration guard.
SURVEY = """if = {
 limit = { check_variable = { nbd_span > 0 } check_variable = { nbd_span < 25000 } }
 for_loop_effect = {
  start = nbd_lo end = nbd_hi add = 400 value = nbd_page
  set_temp_variable = { nbd_next = nbd_page }
  add_to_temp_variable = { nbd_next = 400 }
  if = { limit = { check_variable = { nbd_next > nbd_hi } } set_temp_variable = { nbd_next = nbd_hi } }
  for_loop_effect = {
   start = nbd_page end = nbd_next value = nbd_item
   log = "NBD_NAME [?nbd_item|0] [?nbd_item.GetTokenKey]"
  }
 }
}
"""


def sample(prefix, salt):
    return "nbd_"+sha256(f"{prefix}.{salt}".encode()).hexdigest()[:10]


def idea(key, rate, group="country"):
    return (f"ideas = {{ {group} = {{ {key} = {{ picture = generic_army_support "
            f"allowed = {{ always = yes }} modifier = {{ supply_consumption_factor = {rate} }} }} }} }}\n")


def dynamic(key, rate, enabled=True):
    gate="yes" if enabled else "no"
    return f"{key} = {{ enable = {{ always = {gate} }} supply_consumption_factor = {rate} }}\n"


def make_addon(root, which, salt):
    # Two independent packs. A shared filename resolves according to playset order.
    k={s:sample(which+s,salt) for s in ("normal","hidden","absent","synced","shared","dyn","off","reg","noise")}
    p=root/"common"
    for file,kind,rate,group in [
        ("00001","normal","0.07","country"),("my","hidden","-0.07","hidden_ideas"),
        ("zzz","absent","0.23","country"),("nbd","synced","0.04","country")]:
        put(p/f"ideas/{file}_nbd_{which}.txt",idea(k[kind],rate,group))
    put(p/"ideas/nbd_shared.txt",idea(k["shared"],"0.11"))
    put(p/f"dynamic_modifiers/nbd_{which}.txt",dynamic(k["dyn"],"0.08")+
        dynamic(k["off"],"0.39",False)+dynamic(k["reg"],"-0.08"))
    put(p/f"synchronized_dynamic_tokens/nbd_{which}.txt",
        "\n".join(k[x] for x in ("noise","synced","reg"))+"\n")
    label = "甲" if which=="a" else "乙"
    names = ("普通","隐藏","未持有","预登记","同名文件","动态","停用","已登记动态","占位")
    put(root/f"localisation/simp_chinese/nbd_{which}_l_simp_chinese.yml",
        "l_simp_chinese:\n"+"".join(f' {key}:0 "{label}{title}"\n' for key,title in zip(k.values(),names)),True)
    put(root/"descriptor.mod",f'name="Discovery {which}"\nsupported_version="1.20.2.*"\n')
    return k


def content_actions(packs, action):
    out=""
    for k in packs:
        for field in ("normal","hidden","synced"):
            out+=f"{action}_ideas = {k[field]}\n"
        for field in ("dyn","off","reg"):
            out+=f"{action}_dynamic_modifier = {{ modifier = {k[field]} }}\n"
    return out+"force_update_dynamic_modifier = yes\n"


def controls(k):
    return f"""set_temp_variable = {{ nbd_k = token:{k['synced']} }}
log = "NBD_FORMAT key=[?nbd_k.GetTokenKey] name=[?nbd_k.GetTokenLocalizedKey] suffix=[NbdSuffix] done"
log = "NBD_FORMAT fixed=[NbdFixed] done"
log = "NBD_FORMAT expr=[NbdExpression] done"
set_temp_variable = {{ nbd_k = token:{k['reg']} }}
log = "NBD_REGISTERED [?nbd_k|0] [?nbd_k.GetTokenKey]"
"""


def setup(name, order, salt="one", folder=OUTPUT/MOD, reader=None, diagnostic=True,
          reverse_names=False, swap_paths=False):
    meta=prepare(name,folder=folder.resolve(),review=True)
    run=BASE/"runs"/name
    prof=run/"profile"
    fix=run/"fixture"
    paths = dict(zip("ab", "ba" if swap_paths else "ab"))
    meta["pack_dirs"] = paths
    keys={which:make_addon(run/paths[which],which,salt) for which in "ab"}
    meta["pack_names"] = {key: "Discovery "+key for key in "ab"}
    if reverse_names:
        for which in "ab":
            desc = run/paths[which]/"descriptor.mod"
            old = meta["pack_names"][which]
            new = "Discovery "+("2" if which == "a" else "1")+" "+which
            put(desc, desc.read_text(encoding="utf-8").replace(old, new))
            meta["pack_names"][which] = new
    for which in order:
        path=run/paths[which]
        put(prof/f"mod/{paths[which]}.mod",(path/"descriptor.mod").read_text(encoding="utf-8")+f'\npath="{path.as_posix()}"\n')
    mods=["mod/light.mod","mod/fixture.mod"]+[f"mod/{paths[which]}.mod" for which in order]
    put(prof/"dlc_load.json",json.dumps(dict(enabled_mods=mods,disabled_dlcs=[])))
    if diagnostic:
        put(fix/"common/ideas/00000_nbd.txt",idea(LOW,"0.01"))
        put(fix/"common/ideas/zzzzzz_nbd.txt",idea(HIGH,"0.01"))
    k=keys["a"]
    put(fix/"common/scripted_localisation/nbd.txt",f"""defined_text = {{ name = NbdSuffix text = {{ localization_key = "idea_desc|[?nbd_k.GetTokenKey]" }} }}
defined_text = {{ name = NbdFixed text = {{ localization_key = "idea_desc|{k['synced']}" }} }}
defined_text = {{ name = NbdExpression text = {{ localization_key = "idea_desc|var:nbd_k" }} }}
""")
    # Keep the reader separate from fixture actions and assertions.
    body=RANGE+SURVEY if reader is None else reader
    put(fix/"common/scripted_effects/nbd.txt","nbd_reader = {\n"+body+"}\n")
    actions='add_namespace = nbd\ncountry_event = { id = nbd.1 hidden = yes is_triggered_only = yes immediate = {\n'
    if diagnostic:
        actions+=controls(k)
    for phase,op in (("base",""),("owned",content_actions(keys.values(),"add")),
                     ("partial",content_actions([keys["a"]],"remove")),("clear",content_actions([keys["b"]],"remove"))):
        actions+=op+f'log = "NBD_PHASE {phase} [?modifier@supply_consumption_factor|5]"\n'
        if phase=="owned" or reader is not None:
            actions+="nbd_reader = yes\n"
    actions+=f'log = "{meta["marker"]}"\n}} }}\n'
    put(fix/"events/nbr.txt",actions)
    put(fix/"common/on_actions/nbr.txt","on_actions = { on_startup = { effect = { GER = { country_event = { id = nbd.1 } } } } }\n")
    meta.update(keys=keys,mods=mods,order=order,reader_sha256=sha256(body.encode()).hexdigest())
    put(run/"prepared.json",json.dumps(meta,indent=2))
    return meta


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("name")
    p.add_argument("--order",choices=("ab","ba"),default="ab")
    p.add_argument("--salt",default="one")
    p.add_argument("--reverse-names",action="store_true")
    p.add_argument("--swap-paths",action="store_true")
    m=setup(**vars(p.parse_args()))
    print(json.dumps({k:m[k] for k in ("marker","profile","order")}))
