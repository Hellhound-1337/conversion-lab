from contextlib import closing
import http.client
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.parse import urlencode

import experiment
import experiment_history as h
import forge_workbench as w

DESIGN={"control":"control","metric":"Completed sign-up","baseline":"10","mde":"3.5","alpha":"5","power":"80",
        "alternative":"two-sided","source":"fictional","design":"exploratory"}
WK1={"history_group":"experiment-z","history_label":"First window","history_start":"2026-10-01","history_end":"2026-10-07"}
WK2={**WK1,"history_label":"Second window","history_start":"2026-10-08","history_end":"2026-10-14"}
SECOND=experiment.DEMO.replace(b"2400,348",b"2400,300").replace(b"2400,240,",b"2400,216,")


def save(store,meta,raw=experiment.DEMO,settings=DESIGN):
    return store.save(meta,settings,raw,experiment.report(raw,settings))


class PersistentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)
        self.s=h.History(self.path)

    def test_exact_persisted_replay_no_duplicate(self):
        a=save(self.s,WK1)
        self.assertEqual(save(self.s,WK1),a)
        reopened=h.History(self.path)
        r=reopened.replay(a)
        self.assertEqual(len(reopened.listing()),1)
        self.assertEqual(r["result"],experiment.report(experiment.DEMO,DESIGN))
        self.assertEqual(r["result"]["interpretation"],"Exploratory")
        self.assertNotIn("exact_csv",r)
        with closing(sqlite3.connect(reopened.path)) as db:
            self.assertEqual(db.execute("SELECT exact_csv FROM history WHERE scenario_id=?",(a,)).fetchone()[0],experiment.DEMO)

    def test_wholly_different_clocks_still_descriptive(self):
        a,b=(self.s.replay(i) for i in (save(self.s,WK1),save(self.s,WK2,SECOND)))
        result=h.compare(b,a)
        rows={x["arm"]:x for x in result["arms"]}
        self.assertTrue(result["no_cross_run_inference"])
        self.assertEqual(result["prior"]["id"],a["id"])
        self.assertAlmostEqual(rows["control"]["change"],-.01)
        self.assertAlmostEqual(rows["short-copy"]["change"],-.02)
        self.assertNotIn("p_value",rows["short-copy"])

    def test_incompatible_or_overlapping_rejected(self):
        a=self.s.replay(save(self.s,WK1))
        for meta,design in ((WK2,{**DESIGN,"metric":"Different metric"}),
            (WK2,{**DESIGN,"alternative":"greater"}),(WK2,{**DESIGN,"alpha":"1"}),
            (WK2,{**DESIGN,"source":"authorized-aggregate"}),({**WK2,"history_group":"another"},DESIGN),
            ({**WK2,"history_start":"2026-10-05"},DESIGN)):
            with self.subTest(meta=meta,design=design),self.assertRaises(ValueError):
                h.compare(a,self.s.replay(save(self.s,meta,SECOND,design)))
        with self.assertRaises(ValueError):
            h.compare(a,a)

    def test_reformatted_identical_counts_not_distinct_window_evidence(self):
        a=b"arm,assigned,converted,planned_share_pct\ncontrol,47,11,50\nslate,53,19,50\n"
        b=b"arm,assigned,converted,planned_share_pct\nslate,53,19,50.00\ncontrol,47,11,50.00\n"
        prior=self.s.replay(save(self.s,WK1,a))
        current=self.s.replay(save(self.s,WK2,b))
        self.assertNotEqual(prior["result"]["input_sha256"],current["result"]["input_sha256"])
        with self.assertRaisesRegex(ValueError,"identical assigned and converted counts"):
            h.compare(prior,current)
        changed=self.s.replay(save(self.s,WK2,b.replace(b"53,19",b"53,20")))
        comparison=h.compare(prior,changed)
        self.assertTrue(comparison["no_cross_run_inference"])
        slate=next(row for row in comparison["arms"] if row["arm"]=="slate")
        self.assertAlmostEqual(slate["change"],1/53)

    def test_tamper_fail_closed(self):
        sid=save(self.s,WK1)
        with closing(sqlite3.connect(self.s.path)) as db,db:
            db.execute("UPDATE history SET exact_csv=? WHERE scenario_id=?",(SECOND,sid))
        with self.assertRaisesRegex(ValueError,"integrity"):
            self.s.replay(sid)

    def test_bad_input_does_not_create_history_entry(self):
        with self.assertRaises(ValueError):
            self.s.save(WK1,DESIGN,experiment.DEMO,{})
        with self.assertRaises(ValueError):
            save(self.s,{**WK1,"history_end":"not-date"})
        self.assertEqual(self.s.listing(),[])


class HistoryHTTP(unittest.TestCase):
    def test_history_and_replay_through_actual_loopback(self):
        with TemporaryDirectory() as directory,w.server(0,h.History(Path(directory))) as s:
            t=Thread(target=s.serve_forever,daemon=True)
            t.start()
            def ask(path,data=None,header=None):
                with closing(http.client.HTTPConnection("127.0.0.1",s.server_port,timeout=5)) as c:
                    if data is None:
                        c.request("GET",path,headers=header or {})
                    else:
                        c.request("POST",path,urlencode(data),{"Content-Type":"application/x-www-form-urlencoded",**(header or {})})
                    q=c.getresponse()
                    return q.status,q.read().decode(),dict(q.getheaders())
            try:
                self.assertIn("Open saved experiment history",ask("/")[1])
                common={"mode":"upload",**DESIGN,"data":experiment.DEMO.decode(),**WK1}
                self.assertEqual(ask("/analyze",{**common,"output":"view"})[0],200)
                self.assertEqual(s.history.listing(),[])
                self.assertEqual(ask("/analyze",{**common,"output":"save"})[0],200)
                self.assertEqual(ask("/analyze",{**common,**WK2,"data":SECOND.decode(),"output":"save"})[0],200)
                self.assertIn("First window",ask("/history")[1])
                d={row["history_label"]:row["id"] for row in s.history.listing()}
                out=ask("/replay",{"scenario":d["First window"],"output":"json"})
                self.assertEqual(out[0],200)
                self.assertEqual(json.loads(out[1])["result"]["schema"],"m04.fixed-horizon.v1")
                pair={"left":d["First window"],"right":d["Second window"],"output":"view"}
                result=ask("/history-compare",pair)
                self.assertEqual(result[0],200)
                self.assertIn("Exploratory descriptive comparison only",result[1])
                self.assertEqual(ask("/history-compare",pair,{"Origin":"https://external.invalid"})[0],403)
                self.assertEqual(ask("/replay",{"scenario":"../private","output":"json"})[0],422)
            finally:
                s.shutdown()
                t.join(3)
