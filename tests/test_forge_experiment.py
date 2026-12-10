from fractions import Fraction
import http.client
import json
from math import comb
from threading import Thread
import unittest
from urllib.parse import urlencode

import experiment
import forge_workbench as workbench

SETTINGS={"control":"control", "metric":"Known truth", "baseline":"10", "mde":"3.5",
    "alpha":"5", "power":"80", "alternative":"two-sided","source":"fictional","design":"exploratory"}
H=b"arm,assigned,converted,planned_share_pct\n"


def exact_fraction(x,n,x0,n0,kind):
    pool=x+x0
    domain=range(max(0,pool-n0),min(n,pool)+1)
    chance=lambda k: Fraction(comb(n,k)*comb(n0,pool-k),comb(n+n0,pool))
    weights=[chance(k) for k in domain if
             (kind=="two-sided" and chance(k)<=chance(x)) or (kind=="greater" and k>=x) or (kind=="less" and k<=x)]
    return sum(weights)


class NumericalChecks(unittest.TestCase):
    def test_fisher_rational_oracle_many_2x2_tables(self):
        cases=0
        for n in (3,5,9):
            for n0 in (3,6):
                for x in range(n+1):
                    for x0 in range(n0+1):
                        for alt in ("two-sided","greater","less"):
                            self.assertAlmostEqual(experiment.fisher(x,n,x0,n0,alt),float(exact_fraction(x,n,x0,n0,alt)),places=11)
                            cases+=1
        self.assertEqual(cases,660)

    def test_three_arm_multiplicity_known_truth(self):
        r=experiment.report(experiment.DEMO,SETTINGS)
        a,b=r["comparisons"]
        self.assertEqual(r["family"]["comparisons"],2)
        self.assertEqual(r["plan"]["per_arm"],1608)
        self.assertAlmostEqual(a["risk_difference"],.045)
        self.assertAlmostEqual(a["adjusted_p"],2*a["raw_p"])
        self.assertTrue(a["reject_at_family_alpha"])
        self.assertAlmostEqual(b["risk_difference"],.0075)
        self.assertFalse(b["reject_at_family_alpha"])
        self.assertAlmostEqual(a["interval"][0],.02382136379799,places=9)
        self.assertEqual(r["interpretation"],"Exploratory")

    def test_zeros_no_fake_relative_uplift_or_exact_zero_p(self):
        r=experiment.report(H+b"control,20,0,50\nnew,20,0,50\n",SETTINGS)
        self.assertIsNone(r["comparisons"][0]["observed_relative_difference"])
        self.assertEqual(r["comparisons"][0]["raw_p"],1.0)
        r=experiment.report(H+b"control,2500,0,50\nnew,2500,2500,50\n",SETTINGS)
        self.assertIsNone(r["comparisons"][0]["raw_p"])
        self.assertTrue(r["comparisons"][0]["reject_at_family_alpha"])
        self.assertLess(r["comparisons"][0]["raw_log_p"],-700)
        self.assertIn("Below numerical precision",workbench.results(r))

    def test_design_and_srm_are_separate(self):
        f={**SETTINGS,"source":"authorized-aggregate","design":"attested-fixed"}
        r=experiment.report(H+b"control,2500,250,50\nnew,2500,400,50\n",f)
        self.assertEqual(r["interpretation"],"Eligible under the operator-declared fixed design")
        r=experiment.report(H+b"control,2500,250,50\nnew,1000,400,50\n",f)
        self.assertEqual(r["imbalance"]["status"],"mismatch")
        self.assertEqual(r["interpretation"],"Exploratory")
        r=experiment.report(H+b"control,6,3,50\nnew,3,0,50\n",f)
        self.assertIsNone(r["imbalance"]["p_value"])
        self.assertEqual(r["interpretation"],"Exploratory")

    def test_bounds_and_duplicates(self):
        for rows in (b"control,1,2,50\nnew,9,2,50",b"control,10,2,50\ncontrol,9,2,50",
                     b"control,1,1,49\nnew,9,2,50",b"control,25001,1,50\nnew,200,2,50",
                     b"control,20,1,50\nnew;evil,200,2,50"):
            with self.subTest(rows=rows),self.assertRaises(ValueError):
                experiment.report(H+rows,SETTINGS)

    def test_directional_planning_and_diagnostic(self):
        self.assertAlmostEqual(experiment.chisq_sf(3.841458820694,1),.05,places=10)
        self.assertAlmostEqual(experiment.chisq_sf(5.991464547108,2),.05,places=10)
        upper=experiment.planning(.1,.035,"greater",.05,.8,2)
        lower=experiment.planning(.1,.035,"less",.05,.8,2)
        self.assertGreater(upper["per_arm"],lower["per_arm"])
        with self.assertRaises(ValueError): experiment.planning(.1,.12,"less",.05,.8,2)


class HTTPChecks(unittest.TestCase):
    def setUp(self):
        self.s=workbench.server(0)
        self.t=Thread(target=self.s.serve_forever,daemon=True)
        self.t.start()

    def tearDown(self):
        self.s.shutdown()
        self.s.server_close()
        self.t.join(3)

    def run_http(self,path,fields=None,headers=None):
        c=http.client.HTTPConnection("127.0.0.1",self.s.server_port,timeout=4)
        if fields is None:
            c.request("GET",path,headers=headers or {})
        else:
            c.request("POST",path,urlencode(fields),{"Content-Type":"application/x-www-form-urlencoded",**(headers or {})})
        r=c.getresponse()
        out=r.status,dict(r.getheaders()),r.read().decode()
        c.close()
        return out

    def test_integration_validates_import_and_exports_aggregate(self):
        self.assertIn("Conversion Workbench",self.run_http("/")[2])
        legacy=self.run_http("/baseline")
        self.assertIn("Original fixed synthetic experiment",legacy[2])
        self.assertIn("'unsafe-inline'",legacy[1]["Content-Security-Policy"])
        f={**SETTINGS,"mode":"upload","data":(H+b"control,40,4,50\ncustom-var,40,12,50\n").decode(),
           "output":"view","metric":"<local note>"}
        s,h,b=self.run_http("/analyze",f)
        self.assertEqual(s,200)
        self.assertIn("&lt;local note&gt;",b)
        self.assertNotIn("<local note>",b)
        s,h,b=self.run_http("/analyze",{**f,"output":"json"})
        self.assertIn("attachment",h["Content-Disposition"])
        self.assertAlmostEqual(json.loads(b)["comparisons"][0]["risk_difference"],.2)
        self.assertEqual(h["Cache-Control"],"no-store")
        self.assertEqual(self.run_http("/analyze",f,{"Origin":"https://not-local.invalid"})[0],403)
        s,h,b=self.run_http("/analyze",{**f,"data":"PRIVATE_TEXT"})
        self.assertEqual(s,422)
        self.assertNotIn("PRIVATE_TEXT",b)

    def test_upload_never_uses_first_row_as_control(self):
        # Treatment-first is valid CSV but the contrast may not be defined by row order.
        rows=[b"variant-spring,100,30,50\n",b"baseline-winter,100,18,50\n"]
        fields={**SETTINGS,"mode":"upload","data":(H+b"".join(rows)).decode(),"output":"json",
                "alternative":"greater","control":""}
        status,_,body=self.run_http("/analyze",fields)
        self.assertEqual(status,422)
        self.assertIn("Enter the exact predeclared control arm label",body)
        self.assertNotIn("variant-spring",body)
        f={**fields,"control":"baseline-winter"}
        for seq in (rows,list(reversed(rows))):
            a,_,body=self.run_http("/analyze",{**f,"data":(H+b"".join(seq)).decode()})
            self.assertEqual(a,200)
            report=json.loads(body)
            self.assertEqual(report["control"],"baseline-winter")
            self.assertAlmostEqual(report["comparisons"][0]["risk_difference"],float(Fraction(30,100)-Fraction(18,100)))
            self.assertAlmostEqual(report["comparisons"][0]["raw_p"],float(exact_fraction(30,100,18,100,"greater")),places=12)
            self.assertEqual(report["interpretation"],"Exploratory")

    def test_fictional_source_cannot_be_promoted(self):
        f={**SETTINGS,"mode":"demo","data":"","output":"json","source":"authorized-aggregate","design":"attested-fixed"}
        s,_,b=self.run_http("/analyze",f)
        assert s==200
        self.assertEqual(json.loads(b)["interpretation"],"Exploratory")
        self.assertEqual(json.loads(b)["source"],"fictional")
