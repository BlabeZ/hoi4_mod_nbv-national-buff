"""Validate the six-stage Chinese test against the exact game payload and raw log."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from zipfile import ZipFile

from check import BASE, PREFIX, check_errors, read
from engine import require


def replay(data, marker):
    log = PREFIX.sub("",data.decode("utf-8-sig").replace("\r\n","\n"))
    require(re.fullmatch("NBR_DONE_[a-f0-9]{32}",marker) and
            re.findall(r"^NBR_DONE_.*$",log,re.M)==[marker], "wrong completion marker")
    stages = ["base","both","lag","changed","removed","ready"]
    expected = []
    for phase in stages:
        level = "0.25000" if phase=="changed" else "0.15000"
        expected.append(f"NBR2_START {phase} {level} sample=0.15000")
        value = "no" if phase in ("base","removed") else "yes"
        for kind, keys in (("MEMBER","visible hidden icon noicon off"),("VAR","visible hidden")):
            expected.extend(f"NBR2_{kind} {phase} nbr_{s} {value}" for s in keys.split())
    actual = re.findall(r"^NBR2_(?:START|MEMBER|VAR) .*$",log.split(marker)[0],re.M)
    require(actual==expected,"membership, snapshot or settlement data changed")
    require(re.search(r"NBR2_FIXED .*?可见精神.*?\+17\.0%.*?END_FIXED",log,re.S)
            and "NBR2_FMT  END_FMT" in log and "NBR2_TECH  END_TECH" in log,"formatter control changed")
    return dict(game_log_sha256=sha256(data).hexdigest(),marker=marker,stages=stages,
                meta_checks=30,variable_checks=12,disabled_present=True,delta_after_settlement="0.10000",
                scripted_pin_log=bool(re.search(r"^NBR2_PIN 210\b",log,re.M)),
                manual_button_logs=re.findall(r"^NBR2_HOST (.+)$",log,re.M))


def verify_inputs(folder, package, expected_files):
    root = BASE/"runs"/folder
    meta = json.loads(read(root/"prepared.json"))
    profile = root/"profile"
    result = json.loads(read(profile/"result.json"))
    launch = json.loads(read(profile/"launch.json"))
    require(result["ui_review"] and result["tag"]=="GER" and not result["failure"] and not result["dry_run"]
            and all(result[k] for k in ("review_done","process_stopped","launcher_restored",
                                       "user_playset_unchanged","completed","restored_before_exit")),
            "incomplete game or cleanup")
    require(Path(meta["profile"])==profile and all(result[k]==launch[k] for k in
            ("profile","pid","process_start","started","original_hash","changed_hash","playset_hash"))
            and Path(result["profile"])==profile, "launch evidence mismatch")
    require(read(root/"fixture/events/nbr.txt").count(meta["marker"])==1,"event mismatch")
    runtime = Path(meta["folder"])
    require({p.relative_to(runtime).as_posix():sha256(p.read_bytes()).hexdigest()
             for p in runtime.rglob("*") if p.is_file()}==meta["files"], "runtime changed")
    with ZipFile(package) as z:
        require(not z.testzip() and len(z.namelist())==expected_files and
                {n:sha256(z.read(n)).hexdigest() for n in z.namelist()}==meta["files"],
                "archive differs from tested payload")
    return meta, result, profile/"logs"


def check(folder, package, *, expected_files=354, replay_log=replay):
    meta, result, logs = verify_inputs(folder, package, expected_files)
    failures=[]
    errors = check_errors(read(logs/"error.log"),read(logs/"text.log"),failures)
    require(not failures,"unexpected error log")
    report = replay_log((logs/"game.log").read_bytes(),meta["marker"])
    report.update(errors=errors,files=len(meta["files"]),pid=result["pid"],
                  zip_sha256=sha256(package.read_bytes()).hexdigest())
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name",type=str)
    parser.add_argument("archive",type=Path)
    args=parser.parse_args()
    require(re.fullmatch(r"probe-[a-zA-Z0-9_-]+",args.name),"unexpected run name")
    print(json.dumps(check(args.name,args.archive),indent=2))
