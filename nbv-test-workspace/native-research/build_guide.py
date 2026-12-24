"""Vanilla hover guide. No idea or dynamic modifier IDs are included in the payload."""
import json
from struct import pack

from build_routes import BASE, GUI, SLOC, EFFECTS, navigation, once, style, write_output, make_payload as routes

OUTPUT = BASE / "runs/guide"
MOD = "nbv-guide"
HEADERS = {"army": "army_header", "navy": "navy_header",
           "air": "air_header", "special": "special_forces_header",
           "navy_corps": "navy_chief"}
# Group sizes are 15, 9, 9 and 11. Keep the only partial row last.
ORDER = ("army", "navy", "special", "air")


def placement(group, row, column):
    # Navy Overview has one row. The remaining cells are on the scrolling
    # Officer Corps page. Its second navy_header is not our attached instance.
    if group == "navy" and row == 2:
        # navy_chief is a unique child ending at the bottom of the section.
        # Grid x=7, chief x=92. Row 2 starts 35 px above that bottom edge.
        return "navy_corps", (column-1)*71-85, -35
    left, top, pitch = (12, 66, 72) if group == "special" else (2, 60, 74)
    return group, left+pitch*(column-1), top+33*(row-1)


def overlays(nav, locate=placement, headers=HEADERS):
    # The first display of a previously hidden header can precede evaluation
    # of scripted x/y properties. Give each real slot its own fixed origin.
    slots = {}
    for metric,spot in nav.items():
        slots.setdefault(locate(*spot),[]).append(metric)
    for (group,x,y),metrics in slots.items():
        name = f"nbg_slot_{metrics[0]}"
        tests = " ".join(f"check_variable = {{ nbq_metric = {k} }}" for k in metrics)
        visible = "OR = { "+tests+" }" if len(metrics)>1 else tests
        orientation = "lower_left" if group=="navy_corps" else "upper_left"
        yield f"""    {name}_pin = {{
        context_type = player_context
        parent_window_name = {headers[group]}
        window_name = "{name}"
        dirty = nbv_view_revision
        visible = {{ has_country_flag = nbq_active {visible} }}
    }}
""", f"""    containerWindowType = {{
        name = "{name}" size = {{ width = 1 height = 1 }}
        orientation = {orientation} position = {{ x = {x} y = {y} }} clipping = no
        iconType = {{
            name = "{name}_frame" position = {{ x = 0 y = 0 }}
            spriteType = "GFX_nbg_frame" alwaystransparent = yes
        }}
    }}
"""


def border():
    # Uncompressed BGRA DDS. Transparent interior and a fine ochre keyline.
    w,h = 73,33
    header = [124,0x100f,h,w,w*4,0,0]+[0]*11
    header += [32,0x41,0,32,0xff0000,0xff00,0xff,0xff000000,0x1000,0,0,0,0]
    pixels = bytearray()
    for y in range(h):
        for x in range(w):
            a,b = min(x,w-1-x),min(y,h-1-y)
            corner = a<11 and b<9
            if min(a,b)==0:
                pixels.extend((25,177,255,255 if corner else 175))
            elif min(a,b)==1 and corner:
                pixels.extend((120,240,255,255))
            else:
                pixels.extend(bytes(4))
    return b"DDS "+pack("<31I",*header)+pixels


def effects(text, nav):
    text = once(text, "    else = { nbn_totals_layout = yes }",
                "    else_if = { limit = { check_variable = { nbn_list = 3 } } nbg_layout = yes }\n"
                "    else = { nbn_totals_layout = yes }")
    return text + """
nbg_index = {
    set_variable = { nbn_list = 3 }
    nbg_layout = yes
    add_to_variable = { nbv_view_revision = 1 }
}
""" + layout(nav)


def layout(nav, headings=None):
    if headings is None:
        headings = {group: 10001 + i for i, group in enumerate(ORDER)}
    if set(headings) != {spot[0] for spot in nav.values()}:
        raise ValueError("Every group needs entries and one heading")
    text = """nbg_layout = {
    clear_array = nbv_high_entries_cache
    clear_array = nbv_low_entries_cache
    clear_array = nbn_rows
"""
    count = 0
    for group, heading in headings.items():
        if count % 3:
            raise ValueError("Heading would split a row")
        text += f"    add_to_array = {{ nbn_rows = {heading} }}\n"
        for metric, spot in nav.items():
            if spot[0] == group:
                if count % 3 == 0:
                    text += f"    add_to_array = {{ nbn_rows = {count + 1} }}\n"
                text += f"    add_to_array = {{ nbv_high_entries_cache = {metric} }}\n"
                count += 1
    return text + "}\n"


def attach(text, pins):
    text = once(text, "            nbv_close_button_click =", """            nbg_index_button_click = { nbg_index = yes }
            nbv_close_button_click =""")
    text = once(text, "nbn_hint_visible = { check_variable = { nbn_list > 0 } }",
                "nbn_hint_visible = { check_variable = { nbn_list > 0 } check_variable = { nbn_list < 3 } }\n"
                "            nbg_hint_visible = { check_variable = { nbn_list = 3 } }")
    return text.rstrip()[:-1]+"".join(pins)+"}\n"


def interface(text, frames):
    text = once(text, 'position = { x = 300 y = 111 }','position = { x = 295 y = 111 }')
    text = once(text, 'position = { x = 296 y = 111 }','position = { x = 295 y = 111 }')
    marker = '        buttonType = {\n            name = "nbv_filter_button"'
    text = once(text,marker,"""        buttonType = {
            name = "nbg_index_button" position = { x = 573 y = 104 }
            quadTextureSprite = "GFX_button_123x34" buttonText = "nbg_index_label"
            buttonFont = "hoi_16mbs" pdx_tooltip = "nbg_index_tip" clicksound = click_default
        }
        instantTextboxType = {
            name = "nbg_hint" position = { x = 295 y = 111 } font = "hoi_16mbs"
            text = "nbg_hint_text" maxWidth = 275 maxHeight = 24 alwaystransparent = yes
        }
"""+marker)
    text = text.rstrip()[:-1]+"""    containerWindowType = {
        name = "nbg_heading" size = { width = 944 height = 34 }
        instantTextboxType = {
            name = "nbg_group" position = { x = 6 y = 5 } font = "hoi_18mbs"
            text = "nbg_group_label" maxWidth = 930 maxHeight = 24 alwaystransparent = yes
        }
    }
"""
    return text+"".join(frames)+"}\n"


def labels(text, zh, nav):
    data = {
        "nbg_index_label": ("原版明细  44", "Sources  44"),
        "nbg_index_tip": ("列出可对照原版的词条，含零值。点击后按提示查看实时来源。",
                          "Include zeros. Click a row to locate the live vanilla breakdown."),
        "nbg_hint_text": ("含零值，点词条查看位置", "Includes zeros. Click to locate."),
        "nbg_group_label": ("[NbgGroup]","[NbgGroup]"),
        "nbg_group_10001": ("§Y陆军§!     O", "§YArmy§!     O"),
        "nbg_group_10002": ("§Y海军§!     P    ·    后两项在军官团", "§YNavy§!     P    ·    Last two in Officer Corps"),
        "nbg_group_10003": ("§Y特种部队§!     Shift+E", "§YSpecial Forces§!     Shift+E"),
        "nbg_group_10004": ("§Y空军§!     L", "§YAir§!     L"),
    }
    def change(key,value):
        nonlocal text
        old, = (s for s in text.splitlines() if s.startswith(f" {key}:0 "))
        text = once(text,old,f' {key}:0 "{value}"')
    change("nbq_help_label","点 §Y*§! 对照原版来源" if zh else "Click §Y*§! to locate sources.")
    change("nbn_hint_text","上次采集的名单，点分类返回" if zh else "Last snapshot. Select a tab.")
    for metric,spot in nav.items():
        if spot[:2] == ("navy",2):
            for key in (f"nbq_route_{metric}",f"nbv_row_tooltip_{metric}"):
                old, = (s for s in text.splitlines() if s.startswith(f" {key}:0 "))
                new = old.replace("§Y海军总览§!（默认 P）","§Y军官团的海军栏§!（Shift+E）")
                new = new.replace("§YNavy Overview§! (P)","§YOfficer Corps > Navy§! (Shift+E)")
                text = once(text,old,new)
    return text.rstrip()+"\n"+"".join(f' {k}:0 "{v[not zh]}"\n' for k,v in data.items())


def make_payload():
    rows,files = routes()
    nav = navigation(rows)
    style(files,"descriptor.mod",lambda text: once(text,'version="0.2.0"','version="0.3.0"'))
    style(files,EFFECTS,lambda text:effects(text,nav))
    pins,frames=zip(*overlays(nav))
    style(files,GUI,lambda text:attach(text,pins))
    style(files,"interface/nbv.gui",lambda text:interface(text,frames))
    marker = "    name = NBVRowContainer\n"
    style(files,SLOC,lambda text: once(text,marker,marker+"""    text = {
        trigger = { check_variable = { nbn_list = 3 } check_variable = { nbv_row_id > 10000 } }
        localization_key = nbg_heading
    }
"""))
    files[SLOC]+=b'\ndefined_text = { name = NbgGroup text = { localization_key = "nbg_group_[?nbv_row_id]" } }\n'
    for page in range(1,7):
        trigger = f"trigger = {{ check_variable = {{ nbv_page = {page} }} }}"
        style(files,SLOC,lambda text:once(text,trigger,trigger[:-1]+"check_variable = { nbn_list = 0 } }"))
    files["gfx/interface/nbg_frame.dds"] = border()
    files["interface/nbg_guide.gfx"] = b"""spriteTypes = {
    spriteType = { name = "GFX_nbg_frame" texturefile = "gfx/interface/nbg_frame.dds" }
}
"""
    for lang in ("english","simp_chinese"):
        style(files,f"localisation/{lang}/nbv_totals_l_{lang}.yml",
              lambda text:labels(text,lang=="simp_chinese",nav))
    return rows,files


if __name__=="__main__":
    print(json.dumps(write_output(*make_payload(),OUTPUT,MOD,"native_guide"),indent=2,ensure_ascii=False))
