import json
from math import ceil, sqrt
import shutil
from statistics import NormalDist
import subprocess
import unittest
import lab
import workstation


class BrowserMathAndGeneration(unittest.TestCase):
    def test_browser_math_against_legacy_estimator_and_independent_planning(self):
        if not shutil.which("node"):
            self.skipTest("Node is required for parity, not for workstation use")
        scenarios = [(10,13.5,80,1319,132,1281,186),(15,12,90,3000,480,3000,342),
                     (20,25,80,1,0,1,0),(85,90,90,120,120,100,99)]
        code = """
const w=require('./workstation.js');
const rows=JSON.parse(process.argv[1]);
console.log(JSON.stringify(rows.map(([baseline,target,power,na,xa,nb,xb])=>
 w.compute({creative:w.BASE,baseline,target,power,arms:[{n:na,x:xa},{n:nb,x:xb}]}))));
"""
        actual = json.loads(subprocess.check_output(["node","-e",code,json.dumps(scenarios)]))
        for i,(a,b,p,na,xa,nb,xb) in enumerate(scenarios):
            candidate=actual[i]
            legacy=lab.estimate(xa,na,xb,nb)
            result=candidate["descriptive"]
            self.assertAlmostEqual(legacy["effect"],result["difference"])
            self.assertIs(legacy["relative_lift"],None) if not xa else self.assertAlmostEqual(legacy["relative_lift"],result["relative_lift"])
            for x,y in zip(legacy["ci95"],result["newcombe_wilson_interval95"]):
                self.assertAlmostEqual(x,y,places=12)
            pa,pb=a/100,b/100
            center=(pa+pb)/2
            z,zp=NormalDist().inv_cdf(.975),NormalDist().inv_cdf(p/100)
            n=ceil((z*sqrt(2*center*(1-center))+zp*sqrt(pa*(1-pa)+pb*(1-pb)))**2/(pa-pb)**2)
            self.assertEqual(n,candidate["declaration"]["planned_per_arm"])
        self.assertFalse(actual[0]["planned_size_reached"])
        self.assertGreater(actual[0]["descriptive"]["newcombe_wilson_interval95"][0],0)
        self.assertTrue(actual[1]["planned_size_reached"])

    def test_legacy_fixed_report_kept_and_no_new_network_capability(self):
        html=workstation.render()
        self.assertIn("Original fixed synthetic experiment",html)
        self.assertIn("Exploratory: below planned sample",html)
        self.assertIn("connect-src 'none'; form-action 'none'",html)
        self.assertIn('id="work-download"',html)
        self.assertIn("Preview clicks never enter this report",html)
        self.assertNotIn("<script src=",html)
        self.assertEqual(html,workstation.render())
