"""Ensure failed measurements cannot silently pass as a correct source."""
import json
from hashlib import sha256
import unittest

from build_science import BASE, make_payload
from check_science import audit, stages, state
from light.build_light import archive


class ScienceSessions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ev=BASE/"evidence"
        cls.runs=json.loads((cls.ev/"science-sessions.json").read_bytes())
        cls.mix=json.loads((cls.ev/"science-mixed.json").read_bytes())

    def test_sessions_and_screenshots_match_build(self):
        _,files=make_payload()
        package=archive(files)
        digest=sha256(package).hexdigest()
        self.assertEqual({r["case"] for r in self.runs}, {"kr","local","eaw","tno"})
        for r in [*self.runs,self.mix]:
            with self.subTest(case=r["case"]):
                self.assertEqual(digest,r["zip_sha256"])
                self.assertFalse(r["payload_errors"])
                self.assertTrue(r["screenshots"])
                for key,h in r["screenshots"].items():
                    filename=r["name"].removeprefix("probe-")+"-"+key+".jpg"
                    self.assertEqual(sha256((self.ev/filename).read_bytes()).hexdigest(),h)
                if r is not self.mix:
                    self.assertEqual((len(package),len(files)),(r["zip_bytes"],r["files"]))
                    audit(r)

    def test_invalid_identity_or_unexpected_bonus(self):
        for r in self.runs:
            with self.subTest(case=r["case"]), self.assertRaises(ValueError):
                audit(dict(r,targets=[r["targets"][0]+" changed",*r["targets"][1:]]))
            if r["case"]=="tno":
                with self.assertRaises(ValueError):
                    audit(dict(r,custom_values=[r["custom_values"][0],"after 0.95 0.28"]))
            if r["case"]=="eaw":
                with self.assertRaises(ValueError):
                    audit(dict(r,projects=[r["projects"][0].replace("YAK","GER")]))

    def test_mixed_sources_match_individual_controls(self):
        single={s.split(maxsplit=1)[1] for r in self.runs if r["workshop_id"] for s in r["targets"]}
        self.assertEqual({s.split(maxsplit=1)[1] for s in self.mix["targets"]},single)
        self.assertEqual(len(single),5)
        self.assertEqual(len(self.mix["states"]),11)
        _,n,live,p,records,cached,actual=state(self.mix["states"][-1])
        self.assertEqual((n,live,p,records),(60,60,1,1))
        self.assertEqual(actual,cached)
        self.assertEqual(tuple(map(float,cached)),(-.2,.02,.1,-.05,2))


class Measurements(unittest.TestCase):
    def test_cache_and_scopes(self):
        rows = [
            "base 8 8 0 0 0.15 0.15 0 0",
            "lag0 8 9 0 0 0.15 0.15 0 0",
            "fresh0 9 9 0 0 0.15 0.15 0 0",
            "lag1 9 10 0 0 0.15 0.15 0 2",
            "fresh1 10 10 0 0 0.15 0.15 2 2",
        ]
        self.assertEqual(stages("kr",rows),(10,0))
        for bad in ("lag0 8 9 0 0 0.15 0.05 0 0",
                    "lag0 9 9 0 0 0.15 0.15 0 0",
                    "lag0 8 9 0 0 0.15 0.15 0 1"):
            with self.subTest(row=bad), self.assertRaises(ValueError):
                stages("kr",[rows[0],bad]+rows[2:])

    def test_project_and_technology_change_together(self):
        rows=[
            "base 12 12 0 0 0 0 0 0 0 0 0 0",
            "lag0 12 13 0 0 0 -.1 0 -.1 0 .1 0 0",
            "fresh0 13 13 0 0 -.1 -.1 -.1 -.1 .1 .1 0 0",
            "lag1 13 14 0 1 -.1 -.1 -.1 -.2 .1 .1 0 -.05",
            "fresh1 14 14 1 1 -.1 -.1 -.2 -.2 .1 .1 -.05 -.05",
        ]
        self.assertEqual(stages("eaw", rows),(14,1))
        with self.assertRaises(ValueError):
            stages("eaw", rows[:-1]+[rows[-1].replace("1 1 ", "0 0 ",1)])
        with self.assertRaises(ValueError):
            stages("eaw", rows[:-1])
