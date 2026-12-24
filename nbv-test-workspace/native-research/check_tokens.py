"""Replay a bounded token trial or a clean guide run. Read only. No game launch."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from build_guide import BASE, ORDER, navigation, make_payload
from check_routes import check, PREFIX, read, replay, require
from probe_tokens import probe_names
from token_band import analyze


def check_registered(log, tag):
    names = probe_names(tag)
    refs = re.findall(r"^NBZ_REF (\w+) (\d+) (\w+)$",log,re.M)
    require(len(refs)==10 and all(name==key for name,_,key in refs),"token identity")
    start = int(refs[0][1])
    require([(name,int(idx)) for name,idx,_ in refs[:5]] == [(k,start+i) for i,k in enumerate(names)],
            "fixture did not form a pure band")
    lines=[]
    for phase in ("empty","owned","removed"):
        lines.append(f"NBZ_PHASE {phase} first={start} last={start+4} span=4")
        for i,key in enumerate(names[:-1]):
            if phase=="owned" and i in (1,2):
                lines.append(f"NBZ_HIT {phase} {start+i} {key} 样本{i+1}")
            else:
                lines.append(f"NBZ_OTHER {phase} {start+i} {key}")
    require(re.findall(r"^NBZ_(?:PHASE|HIT|OTHER) .*$",log,re.M)==lines,"unexpected sample or membership")
    return {"first":start,"membership_checks":12,"held":names[1:3]}


def check_unknown(log, name):
    rows = re.findall(r"^NBU .*$",log,re.M)
    require(len(rows)==24 and re.fullmatch(r"NBU idea empty \d+ nbu_idea_start 0",rows[1]),
            "missing or malformed idea control")
    names = ["nbu_idea_start"]+["nbu_idea_"+sha256(f"{name}:idea:{i}".encode()).hexdigest()[:8] for i in range(3)]
    first = int(rows[1].split()[3])
    expected = []
    for kind,span in (("idea",4),("dyn",0)):
        for phase,mask in (("empty","0000"),("held","0110"),("partial","0100"),("removed","0000")):
            live = "0.27000" if phase=="partial" else "0.15000"
            expected.append(f"NBU {kind} {phase} span {span} live {live}")
            if kind=="idea":
                expected.extend(f"NBU idea {phase} {first+i} {key} {mask[i]}" for i,key in enumerate(names))
    require(rows==expected, "unsynchronized control changed")
    return dict(first=first,middle=names[1:],membership_checks=16,dynamic_span=0)


def check_index(log, nav):
    sequence = [i for g in ORDER for i,p in nav.items() if p[0]==g]
    lines = ["NBT_INDEX items=44 rows=19 sample=0.00000"]
    for metric in sequence:
        lines.append(f"NBT_PIN {metric}")
    lines.append("NBT_BACK 0 3 0.00000")
    require(re.findall(r"^NBT_.*$",log,re.M)==lines,"game index, slot, cancellation or return mismatch")
    return dict(rows=19,metrics=len(sequence),distinct_slots=len(set(nav.values())),sample_210="0.00000")


def validate(data, marker, name, errors):
    report = replay(data,marker)
    require(report["scripted_pin_log"], "no automatic pin in this session")
    tag = sha256(name.encode()).hexdigest()[:6]
    log,tail = PREFIX.sub("",data.decode("utf-8-sig").replace("\r\n","\n")).split(marker,1)
    report["registered"] = check_registered(log,tag)
    lines = Counter(PREFIX.sub("",errors.replace("\r\n","\n")).splitlines())
    require(lines.pop("incorrect checksum for DLC",0)==1,"review DLC baseline")
    if name=="probe-t1":
        require("NBR2_START clear 0.15000 sample=0.15000" in tail and
                re.findall(r"^NBR2_MEMBER clear (.+)$",tail,re.M)==
                [f"nbr_{key} no" for key in ("visible","hidden","icon","noicon","off")],
                "manual removal not confirmed")
        require("NBZ_NON_IDEA no" in log and any("is not A valid Idea" in s for s in lines)
                and any("requires a localization context" in s for s in lines)
                and any("Trying to do scoped tooltip" in s for s in lines),"lost a negative control")
    elif name=="probe-t2":
        report["band"]=analyze(log,tag)
        bands = list(report["band"]["bands"].values())
        require(bands[0]==bands[1]==bands[2] and len(bands[0]["middle"])==3, "definition set changed")
        require(sum(lines.values())==2 and all(any(f"Token nbband_{tag}_i{i} is a dynamic token" in s
                for s in lines) for i in (0,4)),"band errors")
    elif name=="probe-t3":
        report["unknown"]=check_unknown(log,name)
        require(sum(lines.values())==4 and all(
            any(f"Token nbu_idea_{k} is a dynamic token" in s for s in lines) and
            any(f"dynamic token that does not exist: nbu_dyn_{k}" in s for s in lines)
            for k in ("start","end")),"anchor errors")
    else:
        require(not lines,"unexpected guide errors")
        report["guide"]=check_index(log,navigation(make_payload()[0]))
    report["experiment_errors"]=dict(lines)
    return report


def run(name, archive=None):
    require(re.fullmatch("probe-[a-zA-Z0-9_-]+",name),"invalid folder")
    root = BASE/"runs"/name
    profile=root/"profile"
    result=json.loads(read(profile/"result.json"))
    marker=json.loads(read(root/"prepared.json"))["marker"]
    require(result["completed"] and result["process_stopped"] and result["launcher_restored"]
            and result["user_playset_unchanged"] and not result["dry_run"],"trial incomplete")
    report=validate((profile/"logs/game.log").read_bytes(),marker,name,read(profile/"logs/error.log"))
    if "guide" in report:
        require(archive is not None,"provide the tested ZIP")
        report["payload"]=check(name,archive,expected_files=356)
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("name")
    p.add_argument("archive",type=Path,nargs="?")
    args=p.parse_args()
    print(json.dumps(run(args.name,args.archive),indent=2,ensure_ascii=False))
