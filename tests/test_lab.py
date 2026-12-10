import json
from fractions import Fraction
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import lab

ROOT=Path(__file__).resolve().parents[1]

def ids(variant,n,cohort="holdout"):
    return [v for i in range(n*10+10) if lab.assign(v:=f"test-{cohort}-{i}",cohort)==variant][:n]

def rows(v,cohort="holdout",which=lab.STAGES,base=100):
    return [dict(visitor=v,cohort=cohort,variant=lab.assign(v,cohort),id=v+"-"+event,event=event,second=base+i)
            for i,event in enumerate(which)]

class LabTests(unittest.TestCase):
    def test_assignment_stable_and_distinct_cohorts(self):
        self.assertEqual(lab.assign("holdout-00000","holdout"),"B")
        self.assertEqual(lab.assign("design-00000","design"),"A")
        events=lab.simulate()
        d={r["visitor"] for r in events if r["cohort"]=="design"}
        h={r["visitor"] for r in events if r["cohort"]=="holdout"}
        self.assertFalse(d&h)
        self.assertEqual((len(d),len(h)),(800,2600))

    def test_known_assignment_denominator_includes_unexposed(self):
        a,b=ids("A",2),ids("B",2)
        inputs=rows(a[0])+rows(a[1],which=("assignment",))+rows(b[0])+rows(b[1])
        r=lab.analyze(inputs)["cohorts"]["holdout"]
        self.assertEqual(r["arms"]["A"]["rate"],.5)
        self.assertEqual(r["arms"]["B"]["rate"],1.)
        self.assertEqual(r["arms"]["A"]["exposed"],1)
        self.assertEqual(r["comparison"]["effect"],.5)
        self.assertEqual(r["comparison"]["relative_lift"],1.)

    def test_denominator_sample_and_bounds(self):
        self.assertEqual(lab.plan_per_arm(),1328)
        for a,na,b,nb in ((2,20,3,20),(0,2,2,2),(0,10,0,10),(0,0,1,1)):
            e=lab.estimate(a,na,b,nb)
            if not na: self.assertIsNone(e);continue
            exact=Fraction(b,nb)-Fraction(a,na)
            self.assertAlmostEqual(float(exact),e["effect"])
            low,high=e["ci95"]
            self.assertTrue(-1<=low<=e["effect"]<=high<=1)
            if not a:self.assertIsNone(e["relative_lift"])
        self.assertAlmostEqual(lab.estimate(10,100,15,100)["ci95"][0],-.0436612618431807,13)

    def test_invalid_sequence_and_no_double_count(self):
        v=ids("A",1)[0]
        data=rows(v)
        data[3]["second"]=data[2]["second"]
        bad=lab.analyze(data)
        self.assertEqual(bad["cohorts"]["holdout"]["arms"]["A"]["converted"],0)
        self.assertEqual(bad["quality"]["invalid_sequence_rows"],1)
        self.assertIsNone(bad["cohorts"]["holdout"]["comparison"])
        data[3]["second"]=data[0]["second"]+lab.PLAN["window"]
        good=lab.analyze(data+[data[3].copy()])
        self.assertEqual(good["quality"]["duplicate_rows"],1)
        self.assertEqual(good["cohorts"]["holdout"]["arms"]["A"]["converted"],1)
        data[3]["second"]+=1
        self.assertEqual(lab.analyze(data)["cohorts"]["holdout"]["arms"]["A"]["converted"],0)

    def test_conflicting_duplicates_wrong_variant_and_orphan(self):
        a=ids("A",3)
        a1=rows(a[0])
        conflict={**a1[1],"second":200}
        a2=rows(a[1]); a2[0]["variant"]="B"
        a3=rows(a[2])[1:]
        q=lab.analyze(a1+[conflict]+a2+a3)["quality"]
        self.assertEqual((q["conflicting_rows"],q["wrong_assignment_rows"],q["orphan_rows"]),(2,1,6))
        self.assertEqual(q["input_rows"],sum(v for k,v in q.items() if k!="input_rows"))

    def test_cross_cohort_id_rejected(self):
        with self.assertRaisesRegex(ValueError,"cross cohorts"):
            lab.analyze(rows("same","design")+rows("same","holdout"))

    def test_imbalanced_assignment_suspends_estimate(self):
        a=ids("A",50);b=ids("B",5)
        r=lab.analyze([r for v in a+b for r in rows(v,which=("assignment",))])["cohorts"]["holdout"]
        self.assertTrue(r["sample_ratio_flag"])
        self.assertIsNone(r["comparison"])

    def test_default_fixture_reconciles_against_hand_counts(self):
        r=lab.analyze(lab.simulate())
        a,b=r["cohorts"]["holdout"]["arms"].values()
        self.assertEqual((a["assigned"],a["converted"],b["assigned"],b["converted"]),(1319,132,1281,186))
        self.assertEqual(r["quality"]["input_rows"],8157)
        self.assertFalse(r["cohorts"]["holdout"]["planned_n_reached"])

    def test_malformed_rows_bounded_and_duplicate_json(self):
        q=lab.analyze([None,{}, {"second":True}])["quality"]
        self.assertEqual(q["malformed_rows"],3)
        with self.assertRaises(ValueError):
            lab.analyze([False]*40001)
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"in.json"; p.write_text('[{"id":2,"id":4}]')
            with self.assertRaisesRegex(ValueError,"duplicate JSON"):
                lab.json_read(p)

    def test_cli_demo_and_bad_input(self):
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)/"out"
            subprocess.run([sys.executable,str(ROOT/"lab.py"),"--output",str(out)],check=True,capture_output=True)
            report=json.loads((out/"experiment.json").read_text())
            self.assertEqual(report["fixture_origin"],"Bundled deterministic generator")
            self.assertIn("Preview clicks never enter this report",(out/"index.html").read_text())
            bad=Path(t)/"bad.json"; bad.write_text('{"x":NaN}')
            fail=subprocess.run([sys.executable,str(ROOT/"lab.py"),"--synthetic-json",str(bad),
                                 "--output",str(Path(t)/"bad-output")],check=False,capture_output=True)
            self.assertEqual(fail.returncode,2)
            self.assertFalse((Path(t)/"bad-output").exists())

if __name__=="__main__":
    unittest.main()
