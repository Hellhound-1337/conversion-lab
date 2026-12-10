"""Opt-in, bounded local M04 decision history with exact replay and comparison gates."""
from contextlib import closing
from datetime import date, datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
import os
import re
import sqlite3

import experiment

CAPACITY=120
MAX_FILE=32*1024*1024
DB_NAME="m04-local-history.sqlite3"
REVISION="m04-r080-fixedlook-1"
LINKED_REVISION="m04-r081-link-1"
SETTINGS=("control","metric","baseline","mde","alpha","power","alternative","source","design")
META_FIELDS=("history_group","history_label","history_start","history_end")
HEX=re.compile(r"[0-9a-f]{64}")
DAY=re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
SCHEMA="""CREATE TABLE history (
  scenario_id TEXT PRIMARY KEY,
  recorded_utc TEXT NOT NULL,
  labels TEXT NOT NULL,
  plan TEXT NOT NULL,
  exact_csv BLOB NOT NULL,
  decision_sha TEXT NOT NULL
) WITHOUT ROWID"""


def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False)


def hash_json(obj):
    return sha256(canonical(obj).encode()).hexdigest()


def labels(values):
    if set(values)!=set(META_FIELDS):
        raise ValueError("Provide an experiment ID, scenario label and both inclusive source dates.")
    group,name,start,end=(values[k].strip() for k in META_FIELDS)
    if not experiment.NAME.fullmatch(group) or not re.fullmatch(r"[\w .-]{1,80}",name):
        raise ValueError("Use an opaque experiment ID and a concise scenario label without identifying data.")
    if not DAY.fullmatch(start) or not DAY.fullmatch(end):
        raise ValueError("Enter both inclusive observation dates.")
    try:
        a,b=date.fromisoformat(start),date.fromisoformat(end)
    except ValueError:
        raise ValueError("Enter valid inclusive observation dates.") from None
    if not a<=b<=datetime.now(timezone.utc).date() or (b-a).days>=366:
        raise ValueError("Choose an ordered past or present observation range of at most 366 days.")
    return dict(zip(META_FIELDS,(group,name,start,end)))


def scenario_id(meta,settings,raw,link=None):
    if link:
        return hash_json({"implementation":LINKED_REVISION,"base":scenario_id(meta,settings,raw),"link":link})
    return hash_json({"implementation":REVISION,"source_sha":sha256(raw).hexdigest(),"plan":settings,"meta":meta})


class History:
    def __init__(self,directory):
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError("Choose a real, existing directory for local history.")
        self.path=directory.resolve()/DB_NAME
        self.validate_path()
        if not self.path.exists():
            fd=os.open(self.path, os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            os.close(fd)
            with closing(self._connection()) as db, db:
                db.execute(SCHEMA)
                db.execute("PRAGMA user_version=1")
        with closing(self._connection()) as db:
            ver=db.execute("PRAGMA user_version").fetchone()[0]
            if ver!=1 or db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()!=[("history",)]:
                raise ValueError("Unrecognized history database; no migration or modification attempted.")
            db.execute("SELECT scenario_id, recorded_utc, labels, plan, exact_csv, decision_sha FROM history LIMIT 0")

    def validate_path(self):
        if self.path.is_symlink() or self.path.exists() and (not self.path.is_file() or self.path.stat().st_size>MAX_FILE):
            raise ValueError("History database is not a regular bounded local file.")

    def _connection(self):
        self.validate_path()
        db=sqlite3.connect(self.path,timeout=2)
        db.execute("PRAGMA trusted_schema=OFF")
        return db

    def save(self,meta,settings,raw,result,*,plan_id=None,ledger=None):
        clean=labels(meta)
        plan={k:settings[k] for k in SETTINGS}
        now=datetime.now(timezone.utc).isoformat(timespec="seconds")
        checked=experiment.report(raw,plan)
        link=None
        if plan_id:
            if ledger is None:raise ValueError("Original private prospective ledger is required.")
            from prospective import attach
            frozen=ledger.reopen(plan_id)
            day=date.fromisoformat(now[:10])
            link={"plan_id":plan_id,"plan_sha":hash_json(frozen),"as_of":day.isoformat()}
            checked=attach(frozen,checked,as_of=day,observation=clean)
            result=checked
        sid=scenario_id(clean,plan,raw,link)
        digest=hash_json(result)
        if digest!=hash_json(checked):
            raise ValueError("The supplied decision does not reproduce from its source and settings.")
        with closing(self._connection()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            exists=db.execute("SELECT scenario_id FROM history WHERE scenario_id=?",(sid,)).fetchone()
            if not exists:
                if db.execute("SELECT COUNT(*) FROM history").fetchone()[0]>=CAPACITY:
                    raise ValueError("This local history has reached 120 entries. Choose a new approved history directory.")
                db.execute("INSERT INTO history VALUES(?,?,?,?,?,?)",
                           (sid,now,canonical(clean),canonical({"settings":plan,"link":link} if link else plan),raw,digest))
        # An existing exact identity is a no-op, not an overwrite.
        saved=self.replay(sid,ledger=ledger)
        if saved["decision_sha"]!=digest:
            raise ValueError("Saved decision does not match the fresh result.")
        return sid

    def listing(self):
        with closing(self._connection()) as db:
            rows=db.execute("SELECT scenario_id,recorded_utc,labels FROM history ORDER BY recorded_utc DESC,scenario_id LIMIT ?",(CAPACITY,)).fetchall()
        return [{"id":key,"recorded_utc":utc,**labels(json.loads(meta))} for key,utc,meta in rows if HEX.fullmatch(key)]

    def replay(self,sid,*,ledger=None):
        if not HEX.fullmatch(sid):
            raise ValueError("Choose a valid saved scenario ID.")
        with closing(self._connection()) as db:
            row=db.execute("SELECT recorded_utc,labels,plan,exact_csv,decision_sha FROM history WHERE scenario_id=?",(sid,)).fetchone()
        if not row:
            raise ValueError("Saved scenario does not exist in this local history.")
        utc,meta,plan,raw,digest=row
        meta,plan=json.loads(meta),json.loads(plan)
        link=None
        if set(plan)=={"settings","link"}:
            plan,link=plan["settings"],plan["link"]
            if (not isinstance(link,dict) or set(link)!={"plan_id","plan_sha","as_of"}
                    or not all(isinstance(v,str) for v in link.values()) or link["as_of"]!=utc[:10]):
                raise ValueError("Saved plan-link integrity check failed.")
        if (set(plan)!=set(SETTINGS) or not all(type(v) is str for v in plan.values()) or
            not isinstance(raw,bytes) or len(raw)>experiment.MAX_BYTES or labels(meta)!=meta or
            scenario_id(meta,plan,raw,link)!=sid):
            raise ValueError("Saved source or design integrity check failed. No replay was reported.")
        r=experiment.report(raw,plan)
        if link:
            if ledger is None:raise ValueError("Original private prospective ledger is required for exact replay.")
            from prospective import attach
            frozen=ledger.reopen(link["plan_id"])
            if hash_json(frozen)!=link["plan_sha"]:
                raise ValueError("Original frozen plan no longer matches; no substitute analysis was shown.")
            r=attach(frozen,r,as_of=date.fromisoformat(link["as_of"]),observation=meta)
        if not HEX.fullmatch(digest) or digest!=hash_json(r):
            raise ValueError("Recomputed decision differs from the saved revision; do not mix versions.")
        return {"id":sid,"recorded_utc":utc,"meta":meta,"result":r,
                "decision_sha":digest,"implementation":LINKED_REVISION if link else REVISION}


def profile(r):
    """Strict compatibility, excluding only independently changed outcome counts."""
    f,a=r["family"],r["arms"]
    return (r["schema"],r["source"],r["design_attestation"],r["metric"],r["control"],r["baseline"],r["mde"],
            r["plan"]["power"],f["alpha"],f["alternative"],f["method"],
            tuple(sorted((k,Decimal(v["share_pct"])) for k,v in a.items())))


def compare(a,b):
    if a["result"].get("prospective_plan") or b["result"].get("prospective_plan"):
        raise ValueError("Review plan-linked looks separately; these are not independent runs.")
    if (a["id"]==b["id"] or a["implementation"]!=b["implementation"] or
        a["meta"]["history_group"]!=b["meta"]["history_group"] or profile(a["result"])!=profile(b["result"])):
        raise ValueError("Compare different scenarios with the same experiment ID, source, metric, design, planned arms and settings.")
    if not (a["meta"]["history_end"]<b["meta"]["history_start"] or b["meta"]["history_end"]<a["meta"]["history_start"]):
        raise ValueError("Comparison history requires disjoint declared date ranges; overlapping snapshots cannot be pooled.")
    # Detect identical semantic snapshots despite reordered rows or a new CSV digest.
    def counts(scenario):
        return {k:(v["assigned"],v["converted"]) for k,v in scenario["result"]["arms"].items()}
    if counts(a)==counts(b):
        raise ValueError("Every arm has identical assigned and converted counts. Review these snapshots separately; changed dates or CSV formatting do not establish a distinct observation.")
    prior,current=sorted((a,b),key=lambda s:s["meta"]["history_start"])
    arm_rows=[]
    for key,cur in current["result"]["arms"].items():
        prev=prior["result"]["arms"][key]
        arm_rows.append({"arm":key,"prior_rate":prev["rate"],"current_rate":cur["rate"],"change":cur["rate"]-prev["rate"],
                         "prior_count":[prev["converted"],prev["assigned"]],"current_count":[cur["converted"],cur["assigned"]]})
    return {"mode":"Exploratory descriptive comparison only","prior":prior,"current":current,"arms":arm_rows,
            "no_cross_run_inference":True}
