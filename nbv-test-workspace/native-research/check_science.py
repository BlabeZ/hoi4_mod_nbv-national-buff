"""Compare state changes and the exact tested build, keeping only control rows."""
import argparse
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
from zipfile import ZipFile

from check_routes import BASE, PREFIX, read, require
from probe_science import CASES

# Expected effects in input order. The test-only tables are never packed.
EXPECTED = {
    "local": [(1,1, "-.12"), (0,1, ".07"), (1,1, "0"), (1,0, "0")],
    "eaw": [(1,0, "-.10","-.10",".10","0"), (1,1, "0","-.10","0","-.05")],
    "kr": [(1,0,"0","0"), (1,0,"0","2")],
    "tno": [(1,0,"-.03")],
}


def state(row):
    label, cached, live, projects, records, *totals = row.split()
    return (label, int(cached), int(live), int(projects), int(records),
            tuple(map(Decimal,totals[::2])), tuple(map(Decimal,totals[1::2])))


def stages(case, rows):
    first,*rest = map(state,rows)
    name, nc, n, p, count, before, actual = first
    require(name=="base" and nc==n and before==actual and p==count, "unclean snapshot baseline")
    require(len(rest)==2*len(EXPECTED[case]), "expected lag and refresh at each step")
    for i,(nt,np,*delta) in enumerate(EXPECTED[case]):
        values=tuple(a+Decimal(d) for a,d in zip(actual,delta,strict=True))
        lag,fresh = rest[i*2:i*2+2]
        require(lag == (f"lag{i}",n,n+nt,p,count+np,actual,values), f"unexpected live change or early refresh {i}: {lag}")
        n,p,count,actual=n+nt,p+np,count+np,values
        require(fresh==(f"fresh{i}",n,n,p,count,actual,actual),f"unexpected refresh {i}: {fresh}")
    return n,p


def audit(record):
    case=record["case"]
    n,p=stages(case,record["states"])
    wid,tag,_=CASES[case]
    require(wid==record["workshop_id"] and tag==record["tag"], "wrong control country or mod")
    require(record["fields"]==list(CASES[case][2]), "wrong metric order")
    require(n==record["distinct_techs"]==record["tech_rows"] and
            p==len(record["projects"])==len(set(record["projects"])), "wrong list length")
    require(len(record["targets"])==len({int(r.split()[0]) for r in record["targets"]})==len(record["expected_techs"]) and
            {r.split()[1] for r in record["targets"]}==set(record["expected_techs"]), "missing control")
    labels={r.split()[1]:r.split(maxsplit=2)[2] for r in record["targets"]}
    require(all(r.split()[0]==str(i) and r.endswith(" "+tag) for i,r in enumerate(record["projects"])), "project order or country")
    if case=="eaw":
        require(len(record["projects"])==1 and record["projects"][0].endswith(" Magical Supply Organisation YAK")
                and labels=={"tech_magical_supply_organisation":"Magitech Depot",
                             "tech_yak_logistics_of_legend":"Logistics of Legend"}, "EaW identity")
    if case=="kr":
        require(labels=={"tech_improved_encryption":"Improved Encryption",
                         "tech_improved_logistics":"Improved Logistics Companies"}, "KR identity")
    if case=="local":
        require(record["record_filter"]==["6 3"], "foreign, duplicate and incomplete records")
        require([s.split()[2] for s in record["projects"]]==["项目甲","项目乙","雷达"],"unexpected completion")
        require(set(labels.values())=={"基础机床","雷达","试验调度系统"}, "control labels")
    if case=="tno":
        require(labels=={"military_infrastructure4":"Modern Military Infrastructure"}, "TNO identity")
        a,b=record["custom_values"]
        require(a.startswith("before ") and b.startswith("after ") and
                [Decimal(y)-Decimal(x) for x,y in zip(a.split()[1:],b.split()[1:],strict=True)]
                == [Decimal("-.02"),Decimal(".05")],"custom modifiers changed")
    require(not record["payload_errors"],"see payload errors")


def check(name, package):
    require(re.fullmatch("probe-s[0-9]+",name),"bad run")
    root=BASE/"runs"/name
    profile=root/"profile"
    m=json.loads(read(root/"prepared.json"))
    result=json.loads(read(profile/"result.json"))
    launch=json.loads(read(profile/"launch.json"))
    require(all(result[k] is True for k in ("completed","process_stopped","restored_before_exit",
                                            "launcher_restored","user_playset_unchanged"))
            and all(launch[k]==result[k] for k in ("pid","profile","started","process_start","original_hash","playset_hash"))
            and result["tag"]==m["tag"] and Path(m["profile"])==profile==Path(result["profile"]), "run metadata")
    with ZipFile(package) as z:
        require(z.testzip() is None and len(z.namelist())==len(m["files"]) and
                {f:sha256(z.read(f)).hexdigest() for f in z.namelist()}==m["files"],"zip mismatch")
    payload=Path(m["folder"])
    require({p.relative_to(payload).as_posix():sha256(p.read_bytes()).hexdigest()
             for p in payload.rglob("*") if p.is_file()}==m["files"],"tested files changed")
    paths={p:(profile/"logs"/(p+".log")).read_bytes() for p in ("game","system","error","text")}
    logs={k:PREFIX.sub("",v.decode("utf-8-sig", errors="replace").replace("\r\n","\n")) for k,v in paths.items()}
    log=logs["game"]
    require(log.count(m["marker"])==1 and log.count("NBS_START "+m["tag"])==1,"wrong run marker")
    case=m["case"]
    if m["workshop_id"]:
        require("Active Mod: "+m["content"] in logs["system"],"workshop mod missing")
        source=json.loads(read(BASE/"evidence/workshop_research.json"))["mods"][m["workshop_id"]]
        require(m["content_sha256"]==source["sha256"]["descriptor.mod"],"sample version changed")
        path=re.findall(r'(?m)^path="([^"]+)"',read(profile/"mod/00_content.mod"))
        require(len(path)==1 and all(sha256((Path(path[0])/k).read_bytes()).hexdigest()==v
                for k,v in source["sha256"].items()),"sample files changed")
    rows=re.findall(r"^NBS_TECH (.*)$",log,re.M)
    require(rows and all(r.split()[0]==str(i) for i,r in enumerate(rows)), "row order")
    seen={r.split()[1] for r in rows}
    keys=[op for op in m["actions"] if not op.startswith("sp:")]
    if case=="local":
        keys.extend([m["tech"],"radio_detection"])
    if case=="eaw":
        keys.append("tech_magical_supply_organisation")
    errors=logs["error"].splitlines()+logs["text"].splitlines()
    record=dict(name=name,case=case,tag=m["tag"],workshop_id=m["workshop_id"],fields=m["fields"],
                content=m.get("content"), descriptor_sha256=m.get("content_sha256"),
                states=re.findall(r"^NBS_STATE (.*)$",log,re.M),
                projects=[re.sub("\x11.","",s) for s in re.findall(r"^NBS_PROJECT (.*)$",log,re.M)],
                record_filter=re.findall(r"^NBS_DIRTY (.*)$",log,re.M),
                custom_values=re.findall(r"^NBS_EXTRA (.*)$",log,re.M),
                tech_rows=len(rows),distinct_techs=len(seen), expected_techs=keys,
                labels_equal_to_key=sum(len(parts)<3 or parts[1]==parts[2] for parts in
                                        (s.split(maxsplit=2) for s in rows)),
                targets=[r for r in rows if r.split()[1] in keys],
                log_sha256={k:sha256(v).hexdigest() for k,v in paths.items()},
                error_and_text_lines=len(errors),
                payload_errors=[s for s in errors if re.search(r"(?i)\bnb[cpqgvnrs]_|nbv\.gui|nbc_projects\.txt|nbr\.txt",s)],
                zip_bytes=package.stat().st_size,files=len(m["files"]),zip_sha256=sha256(package.read_bytes()).hexdigest(),
                screenshots={p.stem:sha256(p.read_bytes()).hexdigest() for p in sorted(root.glob("*.jpg"))})
    audit(record)
    return record


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive",type=Path)
    parser.add_argument("runs",nargs="+")
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    records=[check(name,args.archive) for name in args.runs]
    data=json.dumps(records,ensure_ascii=False,indent=2)+"\n"
    if args.out:
        args.out.write_text(data,encoding="utf-8",newline="\n")
    else:
        print(data,end="")
