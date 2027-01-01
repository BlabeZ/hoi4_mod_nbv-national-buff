"""Build the integrated panel without altering the archived six-tab sources."""
import re

from build_live import GUI, UI, SLOC, EFFECTS, TRIGGERS, once
from live_image import require

PAGES = range(1, 8)
COLUMNS = range(1, 4)  # same geometry as the common section


def replace_range(text, begin, end, replacement=""):
    require(text.count(begin) == 1 and text.count(end) == 1, f"Review {begin}..{end}")
    start = text.index(begin)
    return text[:start] + replacement + text[text.index(end, start):]


def effects(text):
    text = once(text, "nbn_capture=yes", "nbx_capture=yes")
    text = text.replace("set_variable={nbn_list=0}\n", "")
    text = once(text, "nbv_rebuild_cached_lists={", """nbv_select_page_7={
set_variable={nbv_page=7}
nbv_rebuild_view=yes
}
nbv_rebuild_cached_lists={""")
    text = replace_range(text, "nbn_capture={", "nbn_totals_layout={")
    text = replace_range(text, "nbg_index={", "nbx_leave={")
    text = once(text, "nbn_set_rows=yes", "nbn_totals_layout=yes\nnbx_append=yes")
    text = once(text, "nbx_choose={", "nbx_choose={\nclr_country_flag=nbv_window_open")
    # Signed IDs store filter membership without rounding a formatted percentage.
    # The scan advances by ID, not slot. No modifier names enter meta_effect.
    clear = "\n".join(f"clear_array=nbx_group_{i}" for i in PAGES)
    store = "\n".join(f"if={{limit={{check_variable={{nbx_domain={i}}}}}"
                      f"add_to_array={{nbx_group_{i}=nbx_entry}}}}" for i in PAGES)
    show = "\n".join(f"""if={{
 limit={{check_variable={{nbv_page={i}}}}}
 for_each_loop={{
  array=nbx_group_{i} value=nbx_entry
  if={{
   limit={{OR={{has_country_flag=nbv_show_zero check_variable={{nbx_entry > 0}}}}}}
   if={{limit={{check_variable={{nbx_entry < 0}}}}multiply_temp_variable={{nbx_entry=-1}}}}
   add_to_array={{nbx_visible=nbx_entry}}
  }}
 }}
}}""" for i in PAGES)
    return text + """
nbx_capture={
@CLEAR@
set_variable={nbx_seek=0}
while_loop_effect={
 limit={check_variable={nbx_seek < 1000000}}
 break=nbx_stop
 set_temp_variable={nbx_next=0}
 meta_effect={
  text={set_temp_variable={nbx_next=[ITEM]}}
  ITEM="[?ROOT.NBVXNextX]"
 }
 set_temp_variable={nbx_entry=nbx_next}
 if={limit={check_variable={nbx_entry < 0}}multiply_temp_variable={nbx_entry=-1}}
 set_temp_variable={nbx_domain=nbx_entry}
 modulo_temp_variable={nbx_domain=10}
 subtract_from_temp_variable={nbx_entry=nbx_domain}
 divide_temp_variable={nbx_entry=10}
 if={
  limit={check_variable={nbx_entry > nbx_seek}check_variable={nbx_entry < 1000000}}
  set_variable={nbx_seek=nbx_entry}
  if={limit={check_variable={nbx_next < 0}}multiply_temp_variable={nbx_entry=-1}}
  @STORE@
 }
 else={set_temp_variable={nbx_stop=1}}
}
}
nbx_append={
clear_array=nbx_visible
@SHOW@
if={
 limit={check_variable={nbx_visible^num > 0}}
 if={limit={check_variable={nbv_page < 7}}add_to_array={nbn_rows=30000}}
 for_loop_effect={
  start=0 end=nbx_visible^num add=3 value=nbx_start
  set_temp_variable={nbx_row=nbx_start}
  add_to_temp_variable={nbx_row=30001}
  add_to_array={nbn_rows=nbx_row}
 }
}
}
""".replace("@CLEAR@", clear).replace("@STORE@", store).replace("@SHOW@", show)


def triggers(text):
    text = once(text, "check_variable={nbv_page=6}",
                "check_variable={nbv_page=6}\ncheck_variable={nbv_page=7}")
    for i in COLUMNS:
        text += f"""
nbx_resolve_{i}={{
 set_temp_variable={{nbx_item=0}}
 if={{
  limit={{check_variable={{nbv_row_id > 30000}}}}
  set_temp_variable={{nbx_index=nbv_row_id}}
  add_to_temp_variable={{nbx_index={i-30002}}}
  if={{
   limit={{check_variable={{nbx_index < nbx_visible^num}}}}
   set_temp_variable={{nbx_item=nbx_visible^nbx_index}}
  }}
 }}
 check_variable={{nbx_item > 0}}
}}
"""
    return text


def scripted_gui(text):
    for line in ('nbv_tab_6={image="[nbv_tab_6_sprite]"}', 'nbv_tab_6_click={nbv_select_page_6=yes}'):
        text = once(text, line, line+'\n'+line.replace('6', '7'))
    visible = "".join(f"nbx_cell_{i}_visible={{nbx_resolve_{i}=yes}}\n" for i in COLUMNS)
    text = replace_range(text, "nbv_filter_button_visible={", "nbv_empty_state_visible={", visible)
    text = once(text, "check_variable={nbn_list=0}", "check_variable={nbx_visible^num=0}")
    text = replace_range(text, "nbn_advisors_button_click={", "nbv_high_hitbox_1_click={")
    actions = "".join(f"""nbx_hitbox_{i}_click={{
 if={{
  limit={{nbx_resolve_{i}=yes}}
  set_variable={{nbx_pick=nbx_item}}
  nbx_choose=yes
 }}
}}
""" for i in COLUMNS)
    text = replace_range(text, "nbx_tab_click={", "nbv_close_button_click={", actions)
    text = replace_range(text, "nbx_catalogue={", "nbx_breakdown={")
    return once(text, "nbx_more_back_click={nbx_list=yes}", "nbx_more_back_click={nbx_return=yes}")


def scripted_loc(text):
    text = replace_range(text, "text={trigger={check_variable={nbn_list=4}}",
                         "text={trigger={check_variable={nbv_row_id=10000}}", """text={trigger={check_variable={nbv_row_id=30000}}localization_key=nbx_heading_row}
text={trigger={check_variable={nbv_row_id > 30000}}localization_key=nbx_row}
""")
    text = text.replace("check_variable={nbn_list=0}", "")
    text = re.sub(r"(?m)^defined_text=\{name=Nb[gx]Group .*\n", "", text)
    sprite = text[text.index("defined_text={\nname=nbv_tab_6_sprite"):text.index("defined_text={name=NbqMetric")]
    text += "\n" + sprite.replace("6", "7") + """
defined_text={
 name=NbxEmpty
 text={trigger={check_variable={nbv_page=7}check_variable={nbx_group_7^num=0}}localization_key=nbx_no_other}
 text={localization_key=nbx_filtered}
}
"""
    for i in COLUMNS:
        for name in ("Name", "Value", "Tooltip"):
            text += f"""defined_text={{
 name=Nbx{name}{i}
 text={{trigger={{nbx_resolve_{i}=yes}}localization_key=nbx_item_{name.lower()}}}
 text={{localization_key=nbv_empty_text}}
}}
"""
    return text


def layout(text):
    button = 'buttonType={\nname="'
    window = 'containerWindowType={\nname="'
    tab = text[text.index(button+'nbv_tab_1"'):text.index(button+'nbv_tab_2"')]
    tabs = "".join(tab.replace("_1\"", f'_{i}"').replace("x=24 y=60", f"x={24+136*(i-1)} y=60")
                   for i in PAGES)
    text = replace_range(text, button+'nbv_tab_1"', button+'nbv_filter_button"', tabs)
    for begin, end in (("nbn_advisors_row", "nbv_high_heading_row"), ("nbg_heading", "nbg_slot_295"),
                       ("nbc_project_row", "nbg_slot_3"), ("nbx_table", "nbx_breakdown_window")):
        text = replace_range(text, window+begin+'"', window+end+'"')
    heading = text[text.index(window+'nbv_low_heading_row"'):text.index(window+'nbv_high_row"')]
    row = text[text.index(window+'nbv_high_row"'):text.index(window+'nbv_low_row"')]
    extra = heading.replace("nbv_low_", "nbx_") + row.replace("nbv_high_", "nbx_")
    return once(text, window+'nbq_companion"', extra+window+'nbq_companion"')


def labels(text, chinese):
    obsolete = re.compile(r"^ (?:nb[ncpg]_\w+|nbx_(?:hint|header|help|count|prev_ten|next_ten|jump|"
                          r"tno_special|group_\d+|(?:name|value|tip)\d+)):")
    lines = [line.replace("§Y*§! ", "") for line in text.splitlines() if not obsolete.match(line)]
    for i, line in enumerate(lines):
        if line.startswith(" nbv_empty_state:"):
            lines[i] = line.replace("nbv_empty_state:", "nbx_filtered:")
    lines += [' nbv_empty_state:0 "[NbxEmpty]"',
              ' nbv_page_7:0 "其他"' if chinese else ' nbv_page_7:0 "Other"',
              ' nbx_no_other:0 "本局没有需要单独归类的扩展修正。"' if chinese else
              ' nbx_no_other:0 "No unclassified mod modifiers in this game."',
              ' nbx_item_name:0 "[?ROOT.NBVXNameR]"', ' nbx_item_value:0 "[?ROOT.NBVXCalcR]"',
              r' nbx_item_tooltip:0 "§Y[?ROOT.NBVXNameR]§!\n[?ROOT.NBVXCodeR]\n[?ROOT.NBVXLiveR]\n$nbxh$"']
    for i in COLUMNS:
        lines += [f' nbx_name_{i}_text:0 "[NbxName{i}]"', f' nbx_value_{i}_text:0 "[NbxValue{i}]"',
                  f' nbx_tooltip_{i}:0 "[NbxTooltip{i}]"']
    return "\n".join(lines)+"\n"


def sprites(text):
    return once(once(text, "button_148x34.dds", "button_123x34_gray.dds"),
                "button_148x34_light.dds", "button_123x34_alt.dds")


def apply(files, prefix):
    transforms = {UI: layout, GUI: scripted_gui, EFFECTS: effects, TRIGGERS: triggers, SLOC: scripted_loc,
                  "interface/nbv.gfx": sprites}
    for lang in ("simp_chinese", "english"):
        transforms[f"localisation/{lang}/nbv_totals_l_{lang}.yml"] = (
            lambda text, cn=lang == "simp_chinese": labels(text, cn))
    for rel, transform in transforms.items():
        key = prefix+rel
        raw = files[key]
        encoding = "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"
        files[key] = transform(raw.decode(encoding).replace("\r\n", "\n")).encode(encoding)
    del files[prefix+"common/on_actions/nbc_projects.txt"]
    del files[prefix+"events/nbp_preview.txt"]
    # The managed installer owns an events directory in every release.
    files[prefix+"events/nbv.txt"] = b"# No national events needed by the statistics panel.\n"
