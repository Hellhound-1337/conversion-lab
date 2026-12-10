from contextlib import closing
from datetime import datetime,timedelta,timezone
import http.client
import json
from math import exp,pi,sqrt
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.parse import urlencode

import experiment
import experiment_history
import forge_workbench as w
import prospective as p


def options(**kw):
    now=datetime.now(timezone.utc).date()
    return {"label":"Fictional launch","metric":"Completed sign-up","unit":"Assigned user",
            "control":"control","treatments":"short-copy,new-layout","baseline":"10","mde":"3.5",
            "alpha":"5","power":"80","alternative":"two-sided","budget":"2000",
            "start":(now+timedelta(days=1)).isoformat(),"fixed_look":(now+timedelta(days=15)).isoformat(),**kw}


def numerical_tail(a,b):
    # Independent midpoint integration, not NormalDist.cdf or erf.
    lo,hi=max(-10.,a),min(10.,b)
    if lo>=hi:
        return 0.
    steps=16000
    dt=(hi-lo)/steps
    return sum(exp(-.5*(lo+(i+.5)*dt)**2)/sqrt(2*pi)*dt for i in range(steps))


def independent_power(n,p0,p1):
    # z=.9875 quantile; two hypotheses share Bonferroni .05/2, both tails .0125.
    z=2.241402727604947
    center=(p0+p1)/2
    critical=z*sqrt((2/n)*center*(1-center))
    std=sqrt((p0*(1-p0)+p1*(1-p1))/n)
    error=p1-p0
    return numerical_tail((critical-error)/std,10.)+numerical_tail(-10.,(-critical-error)/std)


class PlanningTests(unittest.TestCase):
    def test_independent_midpoint_oracle(self):
        r=p.compute(options())
        self.assertEqual(r["normal_power_search_per_arm"],1608)
        self.assertEqual(r["normal_formula_per_arm"],1608)
        self.assertAlmostEqual(r["approx_power_at_budget"],
                               min(independent_power(2000,.1,.135),independent_power(2000,.1,.065)),places=7)
        self.assertLess(independent_power(1607,.1,.135),.8)
        self.assertGreaterEqual(independent_power(1608,.1,.135),.8)
        alt=r["achievable_mde_at_budget"]
        self.assertAlmostEqual(independent_power(2000,.1,.1+alt),.8,places=7)

    def test_unreachable_budget_and_invalid_directions_are_explicit(self):
        r=p.compute(options(baseline="50",mde="0.1",budget="25"))
        self.assertIsNone(r["normal_power_search_per_arm"])
        self.assertFalse(r["budget_meets_modeled_power"])
        self.assertGreater(r["normal_formula_per_arm"],25_000)
        with self.assertRaises(ValueError):p.compute(options(baseline="1",mde="3.5"))

    def test_persistent_record_tamper_and_future_cutoff(self):
        with TemporaryDirectory() as d:
            l=p.Ledger(Path(d))
            self.assertEqual(l.index(),[])
            self.assertFalse(l.path.exists())
            with self.assertRaises(ValueError):
                l.save(options(start="2026-01-01"))
            r=l.save(options())
            self.assertEqual(l.save(options())["id"],r["id"])
            self.assertEqual(l.reopen(r["id"]),r)
            settings={k:r["plan"]["settings"][k] for k in ("baseline","mde","power","alpha","metric","control","alternative")}
            result=experiment.report(experiment.DEMO,{**settings,"source":"fictional","design":"attested-fixed"})
            attached=p.attach(r,result)
            self.assertFalse(attached["prospective_plan"]["adherence_verified"])
            self.assertEqual(attached["interpretation"],"Exploratory")
            with self.assertRaises(ValueError):
                p.attach(r,{**result,"metric":"a different metric"})
            with closing(sqlite3.connect(l.path)) as db,db:
                db.execute("UPDATE plan SET proof=? WHERE id=?",("0"*64,r["id"]))
            with self.assertRaises(ValueError):
                l.reopen(r["id"])


class PrimaryAppTests(unittest.TestCase):
    def test_primary_route_discovers_freezes_reopens_applies_and_checks(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            with w.server(0,experiment_history.History(root),p.Ledger(root)) as srv:
                t=Thread(target=srv.serve_forever,daemon=True)
                t.start()
                def get(path,values=None,headers=None):
                    with closing(http.client.HTTPConnection("127.0.0.1",srv.server_port,timeout=3)) as c:
                        if values is None:c.request("GET",path)
                        else:c.request("POST",path,urlencode(values),{"Content-Type":"application/x-www-form-urlencoded",**(headers or {})})
                        r=c.getresponse()
                        return r.status,r.read().decode()
                try:
                    self.assertIn("Design before observation",get("/")[1])
                    self.assertIn("Define a fixed-horizon experiment",get("/design")[1])
                    self.assertEqual(get("/prospective",{**options(),"output":"view"})[0],200)
                    self.assertFalse((root/p.FILE).exists())
                    self.assertEqual(get("/prospective",{**options(),"output":"save"})[0],200)
                    ident=srv.plans.index()[0]["id"]
                    replay=get("/plan-reopen",{"id":ident,"output":"json"})
                    self.assertEqual(json.loads(replay[1])["plan"]["normal_power_search_per_arm"],1608)
                    applied=get("/plan-apply",{"id":ident})
                    self.assertIn('name="plan_ref"', applied[1])
                    raw={k:options()[k] for k in ("metric","control","baseline","mde","alpha","power","alternative")}
                    fields={**raw,"mode":"demo","source":"fictional","data":"","design":"attested-fixed","output":"json","plan_ref":ident}
                    result=json.loads(get("/analyze",fields)[1])
                    self.assertEqual(result["prospective_plan"]["id"],ident)
                    self.assertEqual(result["interpretation"],"Exploratory")
                    self.assertEqual(get("/analyze",{**fields,"metric":"Different metric"})[0],422)
                    self.assertEqual(get("/plan-apply",{"id":ident},{"Origin":"https://elsewhere.invalid"})[0],403)
                finally:
                    srv.shutdown()
                    t.join(3)

class LinkedHistoryTests(unittest.TestCase):
    def test_original_plan_required_to_replay_without_status_promotion(self):
        from datetime import date
        with TemporaryDirectory() as d:
            root=Path(d); l=p.Ledger(root); h=experiment_history.History(root)
            r=l.save(options())
            f={k:r["plan"]["settings"][k] for k in ("baseline","mde","power","alpha","metric","control","alternative")}
            f.update(source="fictional",design="attested-fixed")
            result=experiment.report(experiment.DEMO,f)
            meta=dict(history_group="demo-study",history_label="Fictional rehearsal",history_start="2026-01-01",history_end="2026-01-02")
            sid=h.save(meta,f,experiment.DEMO,result,plan_id=r["id"],ledger=l)
            replay=h.replay(sid,ledger=l)
            attach=replay["result"]["prospective_plan"]
            self.assertEqual(attach["id"],r["id"])
            self.assertFalse(attach["adherence_verified"])
            self.assertFalse(attach["checks"]["fixed_look_reached_when_saved"])
            self.assertFalse(attach["checks"]["declared_window_matches"])
            self.assertFalse(attach["checks"]["each_arm_at_exact_planned_count"])
            self.assertEqual(replay["result"]["interpretation"],"Exploratory")
            later=p.attach(r,result,as_of=date.fromisoformat(r["plan"]["settings"]["fixed_look"]),observation=meta)
            self.assertTrue(later["prospective_plan"]["checks"]["fixed_look_reached_when_saved"])
            self.assertFalse(later["prospective_plan"]["adherence_verified"])
            self.assertEqual(h.replay(sid,ledger=l),replay)
            with self.assertRaises(ValueError):h.replay(sid)
            with self.assertRaises(ValueError):experiment_history.compare(replay,replay)
            with closing(sqlite3.connect(l.path)) as db,db:
                db.execute("UPDATE plan SET proof=?",("0"*64,))
            with self.assertRaises(ValueError):h.replay(sid,ledger=l)

    def test_public_crude_difference_from_independent_fractions(self):
        import public_replay
        from fractions import Fraction
        actual=public_replay.replay()
        expected=Fraction(139,11037)-Fraction(239,11034)
        self.assertAlmostEqual(actual["raw_risk_difference"],float(expected),places=14)
        self.assertEqual(actual["arms"]["active"]["assigned"]+actual["arms"]["placebo"]["assigned"],22071)
        self.assertTrue(actual["randomized_as_reported"])
        self.assertFalse(actual["fixed_look_adherence_verified"])
        lo,hi=actual["approximate_newcombe_interval_naive"]
        self.assertTrue(lo<float(expected)<hi<0)
