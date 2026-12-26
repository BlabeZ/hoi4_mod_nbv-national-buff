"""Private names for generated and playset-specific country modifiers.

Use the active playset's translations of the underlying equipment, projects,
tactics and operations. Prefer active translations except for the small
set of titles with broken inline resources or unevaluated scripts.
"""
from itertools import product
import re


def unsafe_title(text):
    """Check the in-game log form and the corresponding source notation."""
    return bool(re.search(r"[\x11§](?![GRWY!])|[\x13£]GFX_DoctorsStrike_intern\b", text))

EQUIPMENT = """
    amphibious_mechanized_equipment anti_air_equipment anti_tank_equipment
    armored_car_equipment artillery_equipment rocket_artillery_equipment
    motorized_rocket_equipment super_heavy_artillery_equipment
    self_propelled_super_heavy_artillery_equipment ballistic_missile_equipment convoy
    explosive_ammo_equipment floating_harbor_equipment guided_missile_equipment
    helicopter_equipment infantry_equipment strat_bomber_intercontinental_equipment
    mechanized_equipment mothership_equipment motorized_equipment motorbike_equipment
    nuclear_missile_equipment small_plane_airframe cv_small_plane_airframe
    transport_plane_equipment railway_gun_equipment repair_ship_hull
    sam_missile_equipment armored_support_vehicle super_heavy_railway_gun_equipment
    support_equipment support_ship_hull light_tank_chassis medium_tank_chassis
    heavy_tank_chassis modern_tank_chassis super_heavy_tank_chassis
    amphibious_tank_chassis land_cruiser_chassis train_equipment jet_fighter_equipment
    rocket_interceptor_equipment
""".split()

COST = """
    academy_spirit army_spirit division_command_spirit naval_academy_spirit navy_spirit
    naval_command_spirit air_force_academy_spirit air_force_spirit
    air_force_command_spirit cat_light_armor cat_medium_armor cat_heavy_armor
    cat_anti_tank cat_anti_air cat_mechanized_equipment cat_fortification
    cat_heavy_fighter cat_strategic_bomber cat_scout_plane cat_production
    cat_synth_rubber cat_synth_oil cat_armored_cars cat_special_forces_generic
    cat_torpedoes cat_ship_light_battery cat_ship_medium_battery cat_ship_heavy_battery
    cat_air_guns cat_air_engine cat_air_bombs cat_maritime_patrol
    cat_mountaineers_doctrine cat_marines_doctrine cat_paratroopers_doctrine
    cat_rangers_doctrine
""".split()

PROJECTS = """
    sp_air_axial_jet_engine sp_naval_nuclear_torpedo sp_naval_submarine_carrier
    sp_naval_support_ships sp_naval_escort_carrier sp_air_radar sp_rocket_interceptor
""".split()

TACTICS = """
    basic_attack basic_defend counterattack assault cc_attack cc_defend cc_storm
    cc_local_strong_point cc_withdraw encirclement shock tw_attack tw_defend tw_chase
    tw_evade tw_intercept ambush blitz backhand_blow attacker_sb_hold
    attacker_sb_skillful_defence defender_sb_assault defender_sb_reckless_assault
    defender_sb_retake_bridge hold_bridge attacker_hb_attack attacker_hb_rush
    attacker_hb_storm defender_hb_hold defender_hb_skillful_defence guerrilla_tactics
    banzai_charge grand_banzai_charge masterful_blitz masterful_delay urban_defense
    sf_storm sf_barrage sf_armor_supported_assault sf_mouse_holing sf_defense sf_fortify
    sf_ambush
""".split()

OPERATIONS = """
    operation_rescue_general operation_infiltrate_civilian
    operation_infiltrate_armed_forces_army operation_infiltrate_armed_forces_navy
    operation_infiltrate_armed_forces_airforce operation_steal_tech_civilian
    operation_targeted_sabotage_industry operation_targeted_sabotage_infrastructure
    operation_targeted_sabotage_resources operation_steal_tech_army
    operation_steal_tech_navy operation_steal_tech_airforce
    FRA_instigate_workers_revolution_britain FRA_instigate_workers_revolution_italy
    FRA_instigate_workers_revolution_spain FRA_instigate_workers_revolution_germany
    FRA_coup_in_north_africa FRA_coup_in_syria FRA_coup_in_indochina
    FRA_coup_in_central_africa FRA_coup_in_west_africa FRA_coup_in_madagascar
    heavy_water_raid bruneval_raid capture_tito rescue_mussolini raid_trotskys_villa
    murder_trotsky nuclear_espionage operation_warsaw_uprising
    operation_SIA_sabotage_indochina_ports
""".split()


def equipment():
    yield from EQUIPMENT
    for carrier, role in product(("", "cv_"), ("cas", "naval_bomber", "suicide")):
        stem = f"{carrier}small_plane_{role}_airframe"
        if role != "cas":
            yield stem
        for i in range(5 if carrier else 6):
            yield f"{stem}_{i}"
    for role in ("medium_plane_fighter", "medium_plane_scout_plane", "large_plane_maritime_patrol_plane"):
        stem = f"{role}_airframe"
        yield stem
        for i in range(5):
            yield f"{stem}_{i}"
    roles = ("aa", "artillery", "destroyer", "amphibious", "flame")
    for model in ("light", "medium", "heavy", "super_heavy", "modern"):
        single = model in ("super_heavy", "modern")
        for role in roles[:3] if single else roles:
            stem = f"{model}_tank_{role}_chassis"
            yield stem
            for i in (1,) if single else range(4):
                yield f"{stem}_{i}"


def overhaul_names():
    """Only used on a lookup miss. Never publish third-party localization keys."""
    result = {
        # Equestria at War
        "weather_magic_daily_gain": ("每日天气魔力增长", "Daily weather magic gain"),
        "total_crystal_consumption_reactors": ("反应堆水晶消耗总量", "Total reactor crystal consumption"),
        # Collapsing World. Six of these are explicitly tooltip-only definitions.
        "unit_limit_factory_bonus": ("工厂提供的部队上限加成", "Factory bonus to unit limit"),
        "cic_from_target_factor_tooltip": ("来自目标的民用工厂系数（仅提示）", "Civilian factories from target (tooltip)"),
        "mic_from_target_factor_tooltip": ("来自目标的军用工厂系数（仅提示）", "Military factories from target (tooltip)"),
        "offmap_civilian_factories_tooltip": ("地图外民用工厂（仅提示）", "Off-map civilian factories (tooltip)"),
        "offmap_dockyards_tooltip": ("地图外海军船坞（仅提示）", "Off-map dockyards (tooltip)"),
        "offmap_military_factories_tooltip": ("地图外军用工厂（仅提示）", "Off-map military factories (tooltip)"),
        "daily_popularity_drift": ("每日支持率变化（仅提示）", "Daily popularity drift (tooltip)"),
        # The New Order
        "BRA_bill_support": ("巴西法案支持度", "Brazilian bill support"),
        "BRA_gp_failure_penalty": ("目标未完成时的乐观度惩罚", "Optimism penalty for a missed goal"),
        "BRA_gp_megaproject_bonus": ("大型项目带来的乐观度加成", "Megaproject optimism bonus"),
        "BRA_megaproject_construction_speed": ("大型项目建造速度", "Megaproject construction speed"),
        "BRA_military_weekly_const_power": ("护宪派每周影响力", "Weekly Constitutionalist influence"),
        "BRA_military_weekly_sorbonne_power": ("索邦派每周影响力", "Weekly Sorbonne influence"),
        "BRA_military_weekly_hardliners_power": ("强硬派每周影响力", "Weekly hardliner influence"),
        "BRG_state_food_production": ("地区粮食产量", "State food production"),
        "BRG_supply_consumption": ("补给消耗", "Supply consumption"),
        # No semantics are documented for this numeric definition.
        "kkk": ("未命名修正（kkk）", "Unnamed modifier (kkk)"),
        "GDP_effect_on_poverty_modifier": ("国内生产总值对贫困的影响", "Effect of GDP on poverty"),
        "debt_effect_on_GDP_growth_modifier": ("债务对经济增长的影响", "Effect of debt on GDP growth"),
        "deficit_GDP_growth_modifier": ("赤字对经济增长的影响", "Effect of deficit on GDP growth"),
        "GNG_rnd_modifier": ("广东研发修正", "Guangdong R&D modifier"),
        "MEX_JAP_business_opinion_modifier": ("日本商界好感度", "Japanese business opinion"),
        "MEX_SB_Mex_influence_modifier": ("墨西哥影响力（SB）", "Mexican influence (SB)"),
        "MEX_USA_business_opinion_modifier": ("美国商界好感度", "US business opinion"),
        "Mexico_elTitan_authoritarianism_factor": ("墨西哥威权主义系数", "Mexican authoritarianism factor"),
        "Mexico_elTitan_authoritarianism_monthly": ("墨西哥每月威权主义变化", "Monthly change in Mexican authoritarianism"),
        "chl_liberal_monthly_rate": ("智利自由派每月变化率", "Monthly liberal rate in Chile"),
        "chl_moderate_monthly_rate": ("智利温和派每月变化率", "Monthly moderate rate in Chile"),
        "chl_technocrat_monthly_rate": ("智利技术官僚每月变化率", "Monthly technocrat rate in Chile"),
        "devastation_daily": ("每日破坏程度变化", "Daily change in devastation"),
        "discontent_gain_multiplier": ("不满度增长倍率", "Discontent gain multiplier"),
        "military_R_D_expenditures_factor": ("军事研发开支系数", "Military R&D spending factor"),
        "partification_gain_multiplier": ("党化进度增长倍率", "Partification gain multiplier"),
        "projects_initial_cost": ("项目初始花费", "Initial project cost"),
        "projects_money_cost": ("项目资金花费", "Project funding cost"),
        "projects_monthly_progress": ("项目每月进度", "Monthly project progress"),
        "projects_monthly_progress_multiplier": ("项目每月进度倍率", "Monthly project progress multiplier"),
        "projects_political_power_cost": ("项目政治点数花费", "Project political power cost"),
        "projects_production_units_cost": ("项目生产单位花费", "Project production unit cost"),
        "projects_starting_progress": ("项目初始进度", "Initial project progress"),
        "weekly_discontent_gain": ("每周不满度增长", "Weekly discontent gain"),
        "weekly_partification_gain": ("每周党化进度增长", "Weekly partification gain"),
        "weekly_resource_gain": ("每周资源增长", "Weekly resource gain"),
    }
    for field, zh in (("Despair", "绝望程度"), ("Radicalism", "激进程度"),
                      ("Strength", "强度"), ("Violence", "暴力程度")):
        result[f"BRA_Riots_{field}_Tick_modifier"] = (
            f"巴西骚乱每期{zh}变化", f"Brazilian riots: {field.lower()} change per tick")
    for group, zh in (("business", "商界"), ("creditors", "债权人"), ("people", "民众")):
        result[f"BRA_gp_{group}_optimism_weekly"] = (
            f"{zh}每周乐观度变化", f"Weekly optimism change ({group})")
    for goal, zh in (("development", "发展"), ("education", "教育"), ("energy", "能源"),
                     ("healthcare", "医疗"), ("infrastructure", "基础设施")):
        result[f"BRA_gp_{goal}_progress_bonus"] = (
            f"{zh}目标进度加成", f"{goal.capitalize()} goal progress bonus")
    return result


def generated_names():
    """Keys generated at load time by the four tested playsets, absent from their definitions.

    Prefer live names to translated copies. Keep even unusual, concatenated
    airframe keys as observed. The original ID remains available in the UI.
    """
    result = {
        "modifier_army_sub_unit_camelry_max_org_factor":
            ("$camelry$组织度上限", "$camelry$ maximum organization"),
        "modifier_army_sub_unit_infantry_max_org_factor":
            ("$infantry$组织度上限", "$infantry$ maximum organization"),
        "modifier_army_sub_unit_tatzlwurm_defence_factor":
            ("$tatzlwurm$防御", "$tatzlwurm$ defence"),
        "modifier_army_magical_shock_company_attack_factor":
            ("$magical_shock_company$攻击", "$magical_shock_company$ attack"),
        "modifier_army_magical_shock_company_defence_factor":
            ("$magical_shock_company$防御", "$magical_shock_company$ defence"),
        "local_resources_crystals_factor":
            ("当地水晶产量系数", "Local crystal output factor"),
        "sp_what_is_friendship_speed_factor":
            ("「友谊是什么」研究速度", "Research speed for What Is Friendship"),
        "local_resources_power_factor":
            ("当地电力产量系数", "Local power output factor"),
        "local_resources_uranium_factor":
            ("当地铀产量系数", "Local uranium output factor"),
        "local_resources_consumer_goods_factor":
            ("当地消费品产量系数", "Local consumer goods output factor"),
        "experimental_MBT_equipment_design_cost_factor":
            ("试验型主战坦克设计花费", "Experimental main battle tank design cost"),
        "experimental_SPART_equipment_design_cost_factor":
            ("试验型自行火炮设计花费", "Experimental self-propelled artillery design cost"),
        "cat_strategic_theorem_cost_factor":
            ("战略理论花费", "Strategic theory cost"),
        "tno_construction_laws_cost_factor":
            ("建设法案花费", "Construction laws cost"),
        "tno_healthcare_quality_cost_factor":
            ("医疗质量花费", "Healthcare quality cost"),
        "army_idea_spam_cost_factor":
            ("陆军国家精神花费", "Army national spirit cost"),
        "naval_idea_spam_cost_factor":
            ("海军国家精神花费", "Naval national spirit cost"),
        "dummy_idea_category_1_cost_factor":
            ("国家精神占位项 1 花费", "Idea placeholder 1 cost"),
        "cv_small_plane_suicide_airframe_5_design_cost_factor":
            ("$cv_small_plane_suicide_airframe$ (5) 设计花费", "$cv_small_plane_suicide_airframe$ (5) design cost"),
        "intercontinental_maritime_patrol_plane_airframe_1_design_cost_factor":
            ("$intercontinental_maritime_patrol_plane_airframe$ (1) 设计花费", "$intercontinental_maritime_patrol_plane_airframe$ (1) design cost"),
        "intercontinental_maritime_patrol_plane_airframeairframe_1_design_cost_factor":
            ("$intercontinental_maritime_patrol_plane_airframe$ (airframe 1) 设计花费", "$intercontinental_maritime_patrol_plane_airframe$ (airframe 1) design cost"),
    }

    def add(stems, suffix, zh, en):
        for stem in stems.split():
            name = stem + suffix
            if name in result:
                raise ValueError(name)
            ref = f"${stem}$"
            result[name] = (zh.replace("{ref}", ref), en.replace("{ref}", ref))

    add("""
        cat_combined_operations cat_maneuver_warfare cat_racial_specforce_doctrine city_idea
        defense_minister economy_minister foreign_minister head_of_government
        illiteracy_level_idea intel_minister poverty_level_idea press_laws race_pointer
        rationing_laws security_minister society_development_idea tno_academic_base
        tno_admin_efficiency tno_agriculture tno_army_professionalism tno_child_labor
        tno_conscription tno_draft_exemptions tno_education tno_gender_rights tno_health_care
        tno_immigration tno_income_taxation tno_industrial_equipment tno_industrial_expertise
        tno_lgbt_rights tno_max_workhours tno_military_supervision tno_minimum_wage tno_minorities
        tno_penal_system tno_pensions tno_political_parties tno_pollution tno_press_rights
        tno_public_meetings tno_racial_integration tno_refugees tno_regulations
        tno_religious_rights tno_research_facilities tno_safety tno_security tno_slavery
        tno_trade_laws tno_trade_unions tno_training tno_unemployment tno_vote_franchise tno_women
    """, "_cost_factor", "{ref}花费", "{ref} cost")
    add("""
        APC_artillery_chassis_0 APC_artillery_chassis_1 APC_artillery_chassis_2
        APC_artillery_chassis_3 APC_artillery_chassis_4 APC_artillery_chassis_5 APC_chassis
        APC_equipment IFV_aa_chassis_0 IFV_aa_chassis_1 IFV_aa_chassis_2 IFV_aa_chassis_3
        IFV_aa_chassis_4 IFV_aa_chassis_5 IFV_aa_chassis IFV_aa_equipment IFV_artillery_chassis_0
        IFV_artillery_chassis_1 IFV_artillery_chassis_2 IFV_artillery_chassis_3
        IFV_artillery_chassis_4 IFV_artillery_chassis_5 IFV_artillery_chassis
        IFV_artillery_equipment IFV_chassis IFV_equipment IFV_flame_chassis_0 IFV_flame_chassis_1
        IFV_flame_chassis_2 IFV_flame_chassis_3 IFV_flame_chassis_4 IFV_flame_chassis_5
        IFV_flame_chassis KTZ_giant_tank_equipment MBT_Maus_aa_equipment MBT_Maus_equipment
        MBT_aa_chassis_0 MBT_aa_chassis_1 MBT_aa_chassis_2 MBT_aa_chassis_3 MBT_aa_chassis_4
        MBT_aa_chassis_5 MBT_aa_chassis MBT_aa_equipment MBT_artillery_chassis_0
        MBT_artillery_chassis_1 MBT_artillery_chassis_2 MBT_artillery_chassis_3
        MBT_artillery_chassis_4 MBT_artillery_chassis_5 MBT_artillery_chassis
        MBT_artillery_equipment MBT_chassis MBT_equipment MBT_flame_chassis_0 MBT_flame_chassis_1
        MBT_flame_chassis_2 MBT_flame_chassis_3 MBT_flame_chassis_4 MBT_flame_chassis_5
        MBT_flame_chassis amphibious_tank_equipment anti_air_shoulder_equipment
        anti_ship_cruise_missile_equipment armored_car_chassis asw_helicopter_equipment
        attack_helicopter_equipment bar_leopold_equipment big_sea_monster
        bone_abomination_equipment bone_armor_equipment bugbear_equipment camo_cloak
        cv_fighter_equipment cv_mca_equipment cv_small_plane_cas_airframe_5
        cv_small_plane_naval_bomber_airframe_5 dark_mage_equipment dragon_equipment
        experimental_MBT_chassis experimental_SPART_chassis experimental_helicopter_equipment
        experimental_infantry_equipment fighter_equipment fused_pony_equipment
        griffon_knight_armor gunship_equipment heavy_tank_equipment horse_equipment
        horse_tank_equipment hovercraft_vehicle interceptor_equipment
        intercontinental_maritime_patrol_plane_airframe
        intercontinental_maritime_patrol_plane_airframeuper_large_plane_airframe_1
        kugelpanzer_chassis kugelpanzer_equipment large_plane_maritime_patrol_plane_airframe_5
        large_plane_maritime_patrol_plane_airframeairship_airframe_0
        large_plane_maritime_patrol_plane_airframeairship_airframe_yeti laser_aa_equipment
        light_tank_aa_chassis_4 light_tank_aa_chassis_5 light_tank_amphibious_chassis_4
        light_tank_amphibious_chassis_5 light_tank_artillery_chassis_4
        light_tank_artillery_chassis_5 light_tank_destroyer_chassis_4
        light_tank_destroyer_chassis_5 light_tank_flame_chassis_4 light_tank_flame_chassis_5
        living_factory_equipment magical_artillery_equipment magical_equipment
        magical_tank_equipment mca_equipment medium_plane_fighter_airframe_5
        medium_plane_fighter_airframeairship_airframe_0
        medium_plane_fighter_airframeairship_airframe_yeti medium_plane_scout_plane_airframe_5
        medium_plane_scout_plane_airframeairship_airframe_0
        medium_plane_scout_plane_airframeairship_airframe_yeti modern_tank_aa_chassis_2
        modern_tank_aa_chassis_3 modern_tank_amphibious_chassis_1 modern_tank_amphibious_chassis_2
        modern_tank_amphibious_chassis_3 modern_tank_amphibious_chassis
        modern_tank_artillery_chassis_2 modern_tank_artillery_chassis_3
        modern_tank_destroyer_chassis_2 modern_tank_destroyer_chassis_3
        modern_tank_flame_chassis_1 modern_tank_flame_chassis_2 modern_tank_flame_chassis_3
        modern_tank_flame_chassis monster_equipment pegasus_void_suit pig_equipment
        polar_bear_equipment ponies_of_shadow_equipment roc_equipment scout_helicopter_equipment
        scout_plane_equipment sea_monster self_propelled_super_heavy_anti_air_equipment
        ship_hull_ground_effect_vehicle ship_hull_more_light ship_hull_very_light
        small_plane_cas_airframe_6 small_plane_naval_bomber_airframe_6
        small_plane_suicide_airframe_6 spirit_grenade super_griffons_armor super_griffons_weapon
        super_heavy_tank_aa_chassis_2 super_heavy_tank_aa_chassis_3
        super_heavy_tank_artillery_chassis_2 super_heavy_tank_artillery_chassis_3
        super_heavy_tank_destroyer_chassis_2 super_heavy_tank_destroyer_chassis_3
        super_heavy_tank_flame_chassis_1 super_heavy_tank_flame_chassis_2
        super_heavy_tank_flame_chassis_3 super_heavy_tank_flame_chassis superheavy_tank_chassis
        superheavy_tank_equipment swarm_equipment tatzelwurm_armor_equipment tatzelwurm_equipment
        transport_helicopter_equipment tunnel_drill windigo_equipment yeti_lightning_gun
        zebra_alchemical_toolbelt
    """, "_design_cost_factor", "{ref}设计花费", "{ref} design cost")
    add("""
        sp_air_advanced_helicopter sp_air_advanced_jet_engine sp_air_gunship sp_air_radar_3
        sp_air_radar_4 sp_air_super_large_airframe sp_airborne_artillery sp_alchemical_toolbelt
        sp_alicorn_slayer_gun sp_arcane_laser_cannon sp_camo_cloak sp_cloud_carrier
        sp_deep_rock_drill sp_diving_plane sp_future_bomber sp_future_infantry_rifle
        sp_future_tank sp_grand_astrological_orrery sp_ground_effect_vehicle sp_heavy_knight_armor
        sp_land_advanced_modern_turret sp_land_composite_armor sp_land_hardened_missile_silo
        sp_land_heavy_sam sp_land_hydropneumatic_suspension sp_land_infantry_fighting_vehicles
        sp_land_infantry_mobility_vehicles sp_land_manpads
        sp_land_self_propelled_super_heavy_howitzer_2 sp_lightning_guns
        sp_long_term_tactical_divination sp_magical_assisted_quarries
        sp_magical_earth_shatter_crystal_projectiles sp_magical_force_multiplication
        sp_magical_imperceptibility_studies sp_magical_supply_organisation
        sp_magical_synthetic_mineral_growth sp_magical_telekinetic_fields
        sp_magical_thaumaturgical_diagnoses sp_magical_thaumaturgical_encryption_keys
        sp_modern_commercial_nuclear_reactor sp_naval_armoured_cruiser sp_naval_asroc
        sp_naval_ciws sp_naval_hovercraft sp_naval_supercarrier sp_nuclear_air_to_air_rocket
        sp_nuclear_depth_charges sp_nuclear_land_mines sp_nuclear_naval_mines
        sp_nuclear_rocket_artillery sp_pegasi_void_suit sp_personal_grenade_launcher
        sp_rockets_air_launched_cruise_missile sp_rockets_air_to_air_missile
        sp_rockets_anti_ballistic_missile sp_rockets_anti_radiation_missile sp_spirit_grenades
        sp_starmetal sp_tag_archaeology sp_tag_biology sp_tag_chemistry sp_tag_infantry
        sp_tag_physics sp_tag_ultravisionary sp_temporary_chitin_structures sp_tunnel_drill
        sp_underwater_rail_infrastructure sp_universal_translator
    """, "_speed_factor", "{ref}研究速度", "{ref} research speed")
    add("""
        authoritarian_democrat bolshevism communist conservatism despotism esotericism
        liberal_conservatism liberalism libertarian_socialism market_liberal marxism
        national_populist national_socialism paternal_autocrat paternalism progressivism
        radical_socialist reactionism revolutionary_nationalism social_conservative
        social_democrat social_liberal socialist syndicalist totalist ultranationalism
    """, "_drift_from_guarantees", "境外独立保障产生的{ref}增长", "Foreign {ref} growth from guarantees")
    add("""
        tactic_amphibious_assault tactic_barrage tactic_breakthrough tactic_cunning_ambush
        tactic_delay tactic_elastic_defense tactic_human_wave_tactics tactic_infantry_charge
        tactic_inspired_assault tactic_overwhelming_attack tactic_overwhelming_fire
        tactic_planned_attack tactic_poison_ammo_ambush tactic_relentless_assault
        tactic_seize_bridge tactic_slow_tank_attack tactic_smoke_cover tactic_tactical_withdrawal
        tactic_unexpected_air_support tactic_unexpected_thrust tactic_unyielding_defense
        tactic_vertical_envelopement tactic_zebra_steppe_charge
    """, "_preferred_weight_factor", "{ref}偏好权重", "{ref} preference weight")
    operations = """
        BAK_operation_remove_guarantee CHN_evaluate_EQS_and_CRY_lands
        CHN_infiltrate_border_forts_EQS CHN_infiltrate_northwest_equestria_and_crystal_logi
        CHN_infiltrate_northwest_equestria_and_crystal_rivers CHN_infiltrate_river_forts_EQS
        CHN_operation_infiltrate_EQS CHN_operation_learn_more_infiltration
        CHN_operation_steal_tech_focus FNG_anqing_infiltration
        RCT_operation_overthrow_tyranny_cherry RCT_operation_overthrow_tyranny_magic
        RCT_operation_send_officers_cherry RCT_operation_send_officers_magic
        RCT_operation_smuggle_weapons_cherry RCT_operation_smuggle_weapons_magic
        RCT_operation_spread_harmony_cherry RCT_operation_spread_harmony_magic
        WNG_infiltrate_grover_room WNG_infiltrate_regency_chamber WNG_kidnap_ebonwing
    """
    add(operations, "_risk", "{ref}风险", "{ref} risk")
    add(operations, "_outcome", "{ref}效率", "{ref} effectiveness")
    add(operations, "_cost", "{ref}花费", "{ref} cost")
    # A handful of political categories in TNO are explicitly placeholders.
    for tag, zh, en in (
        ("hog", "政府首脑", "Head of government"), ("minister", "部长", "Minister"),
        ("political", "政治", "Political"), ("socdev", "社会发展", "Social development"),
        ("military", "军事", "Military"), ("misc", "其他", "Miscellaneous"),
    ):
        for i in ((1, 2) if tag == "military" else (1,)):
            result[f"tno_{tag}_dummy_{i}_cost_factor"] = (
                f"{zh}占位项 {i} 花费", f"{en} placeholder {i} cost")
    for i in range(1, 7):
        result[f"test_project_{i}_speed_factor"] = (f"测试项目 {i} 研究速度", f"Test project {i} research speed")

    # The numbered names in TNO refer to slots, not fixed political parties.
    # Direct GetTokenLocalizedKey calls lack the required script context here.
    for limit, groups in (
        (4, "communist despotism fascism national_socialism"),
        (2, "conservatism liberalism paternalism progressivism socialist"),
        (1, "ultranationalism"),
    ):
        for group, i in product(groups.split(), range(1, limit + 1)):
            stem = f"{group}_{i}"
            ref = f"${group}$"
            zh, en = f"{ref}（分支 {i}）", f"{ref} (slot {i})"
            result[stem + "_drift"] = (zh + "每日支持率变化", en + " daily support change")
            result[stem + "_acceptance"] = (zh + "外交接受度", en + " diplomatic acceptance")
            result[stem + "_drift_from_guarantees"] = (
                f"境外独立保障产生的{zh}增长", f"Foreign {en} growth from guarantees")

    # Variant families with no standalone localization in either TNO language.
    for base, role, count, zh, en in (
        ("APC", "aa", 6, "装甲输送车防空型", "APC anti-air"),
        ("APC", "destroyer", 6, "装甲输送车反坦克型", "APC tank destroyer"),
        ("APC", "artillery", 0, "装甲输送车火炮型", "APC artillery"),
        ("IFV", "amphibious", 6, "两栖步兵战车", "Amphibious IFV"),
        ("MBT", "amphibious", 6, "两栖主战坦克", "Amphibious MBT"),
        ("Heavy_tank", "artillery", 4, "重型自行火炮", "Heavy self-propelled artillery"),
        ("Superheavy_tank", "aa", 3, "超重型自行防空炮", "Super-heavy anti-air"),
        ("Superheavy_tank", "artillery", 3, "超重型自行火炮", "Super-heavy self-propelled artillery"),
    ):
        for i in (None, *range(count)):
            ident = f"_{i}" if i is not None else ""
            index = f" ({i})" if i is not None else ""
            result[f"{base}_{role}_chassis{ident}_design_cost_factor"] = (
                f"{zh}底盘{index}设计花费", f"{en} chassis{index} design cost")
    for role, zh, en in (("aa", "防空", "anti-air"), ("amphibious", "两栖", "amphibious"),
                         ("artillery", "火炮", "artillery"), ("flame", "喷火", "flame")):
        for model, title in (("MBT", "主战坦克"), ("SPART", "自行火炮")):
            result[f"MBT_{role}_chassisexperimental_{model}_chassis_1_design_cost_factor"] = (
                f"试验型{title}底盘 1（{zh}型）设计花费", f"Experimental {model} chassis 1 ({en}) design cost")
    return result


def eaw_titles():
    """Name the value at the end of EaW's multiline tooltip, not the whole tooltip.

    Several tooltips contain other, constant bonuses or expressions scoped to
    another country. None of those should look like the current country's value.
    """
    titles = {
        "ADPE_Modifier": ("大气置换引擎的屏卫舰水面可见度", "Displacement engine · Screen surface visibility"),
        "WLWW_Modifier": ("旋风 823 战术轰炸机战略轰炸", "Whirlwind 823 · Strategic bombing"),
        "LCAB_Modifier": ("陶瓷护甲的步兵装备对人攻击", "Ceramic barding · Infantry soft attack"),
        "VMWP_Modifier": ("臂铠轻型坦克对人攻击", "Vambrace · Light tank soft attack"),
        "VMWP_LaR_Modifier": ("臂铠装甲车对人攻击", "Vambrace · Armored car soft attack"),
        "SFDS_Modifier": ("简化枪械设计的步兵装备生产花费", "Simplified firearms · Infantry equipment production cost"),
        "KIR_Balance_1B_Modifier": ("维持制度稳定所需的有执政党省议会数", "Provincial diets with a ruling party needed for stability"),
        "KIR_Balance_2B_Modifier": ("维持制度稳定所需的有执政党市政府数", "Mayoralties with a ruling party needed for stability"),
        "KIR_Balance_X_Modifier": ("制度稳定度", "Institutional stability"),
        "KIR_Balance_Y_Modifier": ("制度稳定度对政治点数的影响", "Political power gain from institutional stability"),
        "KIR_DEL_War_Limit_M1": ("战区营和支援连上限（不计非正规步兵）", "Theater battalion and support limit excluding irregular infantry"),
        "KIR_DEL_War_Limit_M1_A": ("战区营和支援连上限（不计非正规步兵和勇士）", "Theater limit excluding irregular infantry and Valiants"),
        "KIR_DEL_War_RaHP_Revolt": ("后座议员反叛对每日指挥点数的影响", "Backbench revolt · Daily command power gain"),
        "KXN_Overexpansion_Modifier": ("过度扩张对抵抗目标的影响", "Overexpansion · Resistance target"),
        "KXN_Overexpansion_Effect": ("过度扩张对抵抗增长速度的影响", "Overexpansion · Resistance growth speed"),
        "KXN_Overexpansion_Effect_A": ("过度扩张对顺从度增长速度的影响", "Overexpansion · Compliance growth speed"),
        "KXN_Overexpansion_Effect_B": ("过度扩张对抵抗衰减速度的影响", "Overexpansion · Resistance decay speed"),
        "KXN_Overexpansion_Effect_C": ("过度扩张对正当化战争目标时间的影响", "Overexpansion · Justify war goal time"),
        "KXN_Tributary_Taxation_Modifier": ("朝贡税收对建造速度的影响（上限 50%）", "Tributary taxation · Construction speed (50% cap)"),
    }
    for suffix, zh, en in (
        ("1D", "省议会", "Provincial diets"), ("2D", "市政府", "Mayoralties"),
        ("3A", "省市共治", "Diet-mayoralty synarchies"), ("4A", "休会的省议会", "Suspended diets"),
        ("5A", "无代表席位的政党", "Unrepresented parties"),
    ):
        titles[f"KIR_Balance_{suffix}_Modifier"] = (
            f"{zh}对制度稳定度的影响", f"{en} · Institutional stability")
    for suffix, excess in zip("ABCDEF", ("<15", ">15", ">25", ">35", ">45", ">55"), strict=True):
        titles[f"KIR_DEL_War_Limit_M3{suffix}"] = (
            f"超编对制度稳定度的影响（超额营和支援连数 {excess}）",
            f"Institutional stability · Excess battalions and supports {excess}")
    return titles


def plain_names():
    # TNO uses inline doctor sprites and a non-existent singular intern
    # sprite. Keep the job in the title even if icons cannot be rendered.
    return {
        **eaw_titles(),
        "MEX_ds_doctor_intern_radicalism_monthly": (
            "医师和实习医师每月激进程度", "Monthly doctor and intern radicalism"),
        "MEX_ds_doctor_radicalism_monthly": ("医师每月激进程度", "Monthly doctor radicalism"),
        "MEX_ds_intern_radicalism_monthly": ("实习医师每月激进程度", "Monthly intern radicalism"),
    }


def messages():
    result = {
        "hidden_ideas_cost_factor": ("隐藏国家精神花费", "Hidden national spirit cost"),
        "country_cost_factor": ("国家精神花费", "National spirit cost"),
        "country_resource_cost_coal": ("国家煤炭消耗", "National coal consumption"),
        "operation_coup_cost": ("策划政变花费", "Stage a coup cost"),
        "nullCombatTactic_preferred_weight_factor": ("无战术时的偏好权重", "No tactic preference weight"),
    }

    def add(keys, suffix, zh, en):
        for key in keys:
            name = key + suffix
            if name in result or len(name) > 80:
                raise ValueError(name)
            result[name] = (f"${key}${zh}", f"${key}$ {en}")

    add(COST, "_cost_factor", "花费", "cost")
    add(PROJECTS, "_speed_factor", "研究速度", "research speed")
    add(equipment(), "_design_cost_factor", "设计花费", "design cost")
    add(("tactic_" + t for t in TACTICS), "_preferred_weight_factor", "偏好权重", "preference weight")
    add(OPERATIONS, "_cost", "花费", "cost")
    add(OPERATIONS, "_risk", "风险", "risk")
    add((o for o in OPERATIONS if not o.startswith("operation_targeted_sabotage_")),
        "_outcome", "效率", "effectiveness")
    generated, plain = generated_names(), plain_names()
    forced = plain.keys() | {k for k in generated if k.endswith("_drift")}
    for extra in (overhaul_names(), generated, plain):
        if result.keys() & extra.keys() or any(not k.isascii() or len(k) > 96 for k in extra):
            raise ValueError("Review additional localization keys")
        result.update(extra)
    return {("nbf_" if key in forced else "nbw_") + key: pair for key, pair in result.items()}
