from contextlib import contextmanager
from fractions import Fraction
from html import unescape
from itertools import product
from math import comb
from pathlib import Path
import json
import re
import subprocess
import sys
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener,ProxyHandler

import experiment
import rehearsal

ROOT=Path(__file__).resolve().parent.parent
OPENER=build_opener(ProxyHandler({}))


def reference(x,n,y,threshold,alt):
    """Independent rational conditional probability using full enumeration."""
    total=x+y
    attainable=range(max(0,total-n),min(n,total)+1)
    prob={k:Fraction(comb(n,k)*comb(n,total-k),comb(2*n,total)) for k in attainable}
    if alt=="two-sided":
        keep=lambda k:prob[k]<=prob[y]
    elif alt=="less":
        keep=lambda k:k<=y
    else:
        keep=lambda k:k>=y
    return sum(p for k,p in prob.items() if keep(k))<=threshold


def binomial(k,n,p):
    return comb(n,k)*p**k*(1-p)**(n-k)


@contextmanager
def workstation(*args):
    cmd=[sys.executable,"-B","forge_workbench.py","--port","0",*args]
    with subprocess.Popen(cmd,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) as proc:
        try:
            line=proc.stdout.readline()
            url=re.fullmatch(r"Open (http://127\.0\.0\.1:\d+/) \(Ctrl\+C stops\)\n",line)
            if not url:
                raise RuntimeError("Could not start documented exact operator entry.")
            yield url.group(1)
        finally:
            proc.terminate()
            try:
                proc.communicate(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()


def read(base,route,fields=None):
    try:
        r=OPENER.open(base+route,data=urlencode(fields).encode("ascii") if fields else None,timeout=5)
    except HTTPError as exc:
        r=exc
    with r:
        return r.status,r.headers.get("Content-Disposition"),r.read()


def embedded(html):
    data=re.search(rb'<textarea id="report-bytes" hidden>(.*?)</textarea>',html,re.S)
    assert data,html[:300]
    return unescape(data[1].decode()).encode()


class KnownTruth(unittest.TestCase):
    def test_independent_exact_family_probabilities_with_shared_control(self):
        n=8
        alpha=Fraction(1,40)
        p=Fraction(1,4)
        region=rehearsal.rejection_region(n,alpha,"two-sided")
        for alt in ("less","greater","two-sided"):
            mask=rehearsal.rejection_region(n,alpha,alt)
            for x,y in product(range(n+1),repeat=2):
                self.assertEqual(bool(mask[x][y]),reference(x,n,y,alpha,alt))
        for truth in ([p,p],[Fraction(1,2),p],[Fraction(1,8),p]):
            af,tf,ff=Fraction(0),Fraction(0),Fraction(0)
            for c,a,b in product(range(n+1),repeat=3):
                w=binomial(c,n,p)*binomial(a,n,truth[0])*binomial(b,n,truth[1])
                first=reference(c,n,a,alpha,"two-sided")
                second=reference(c,n,b,alpha,"two-sided")
                af+=w*bool(first or second)
                tf+=w*first
                ff+=w*(second or (first and truth[0]==p))
            got=rehearsal.family_probabilities(region,n,p,truth,[i for i,q in enumerate(truth) if q==p])
            self.assertAlmostEqual(got["any_threshold_crossing"],float(af),places=13)
            self.assertAlmostEqual(got["first_treatment_threshold_crossing"],float(tf),places=13)
            self.assertAlmostEqual(got["any_true_null_threshold_crossing"],float(ff),places=13)

    def test_fixed_truth_distinguishes_confounding_and_false_positive(self):
        got=rehearsal.report(rehearsal.DEFAULT)
        rows={q["scenario"]:q for q in got["cases"]}
        self.assertLessEqual(rows["all-null"]["any_threshold_crossing"],.05)
        self.assertGreater(rows["first-increase"]["first_treatment_threshold_crossing"],rows["all-null"]["first_treatment_threshold_crossing"])
        self.assertLess(rows["first-decrease"]["first_risk_difference"],0)
        c=got["composition_stress"]
        self.assertEqual(c["within_stratum_intervention_difference"],0)
        self.assertEqual(c["first_treatment_raw_difference"],.10)
        self.assertGreater(c["first_treatment_threshold_crossing"],.6)
        d=rehearsal.report(dict(rehearsal.DEFAULT,alternative="less"))
        cases={row["scenario"]:row for row in d["cases"]}
        self.assertGreater(cases["first-decrease"]["first_treatment_threshold_crossing"],
                           cases["first-increase"]["first_treatment_threshold_crossing"])

    def test_main_routes_exact_published_and_rehearsal(self):
        with workstation() as base:
            self.assertIn(b'href="/rehearsal"',read(base,"")[2])
            s,name,data=read(base,"rehearsal",dict(rehearsal.DEFAULT,output="json"))
            self.assertEqual(s,200)
            self.assertIn("M04-rehearsal.json",name)
            html_view=read(base,"rehearsal",dict(rehearsal.DEFAULT,output="view"))[2]
            self.assertEqual(embedded(html_view),data)
            self.assertIn(b"Any false threshold",html_view)
            self.assertIn(b'rehearsal-table-help',html_view)
            s,_,data=read(base,"rehearsal",dict(rehearsal.DEFAULT,per_arm="241",output="view"))
            self.assertEqual(s,422)
            self.assertIn(b'tabindex="-1" autofocus',data)
            pub=read(base,"published-analysis.json")
            self.assertEqual(pub[0],200)
            out=json.loads(pub[2])
            expected=Fraction(139,11037)-Fraction(239,11034)
            self.assertAlmostEqual(out["comparisons"][0]["risk_difference"],float(expected),places=14)
            self.assertEqual(out["interpretation"],"Exploratory")
            self.assertIn("published_source",out)
            self.assertFalse(out["published_source"]["clinical_or_commercial_recommendation"])
            self.assertEqual(embedded(read(base,"published-analysis")[2]),pub[2])

    def test_negative_sign_and_no_wrong_source_substitution(self):
        fields=dict(mode="upload",data="arm,assigned,converted,planned_share_pct\nskip,2000,100,50\nbaseline,2000,200,50\n",
          control="baseline",metric="Fictional single action",baseline="10",mde="5",alpha="5",power="80",
          alternative="less",source="fictional",design="exploratory",output="json")
        with workstation() as base:
            status,attachment,raw=read(base,"analyze",fields)
            self.assertEqual(status,200)
            self.assertIn("M04-decision.json",attachment)
            result=json.loads(raw)
            self.assertAlmostEqual(result["comparisons"][0]["risk_difference"],-.05)
            self.assertEqual(result["control"],"baseline")
            html=read(base,"analyze",dict(fields,output="view"))[2]
            self.assertEqual(embedded(html),raw)
            s,name,b=read(base,"analyze",dict(fields,mode="demo"))
            self.assertEqual(s,422)
            self.assertIsNone(name)
            self.assertIn(b"the demo will not replace it",b)
            self.assertNotIn(b"skip,2000,100",b)
            s,name,b=read(base,"analyze",dict(fields,control=""))
            self.assertEqual(s,422)
            self.assertIn(b'<option value="upload" selected>',b)
            self.assertNotIn(b"skip,2000,100",b)


if __name__=="__main__":
    unittest.main()
