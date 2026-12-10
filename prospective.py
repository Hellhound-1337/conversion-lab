"""Prospective fixed-look plans for the existing M04 experiment workbench."""
from contextlib import closing
from datetime import date, datetime, timezone
from math import sqrt
import json
import os
import re
import sqlite3

import experiment as ex
from experiment_history import hash_json, canonical, HEX

FORM=("label","metric","unit","control","treatments","baseline","mde","alpha","power",
      "alternative","budget","start","fixed_look")
METHOD="m04-prospective-normal-v1"
FILE="m04-prospective-plans.sqlite3"
CAPACITY=120


def limit_day(s):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}",s):
        raise ValueError("Enter both dates as YYYY-MM-DD.")
    return date.fromisoformat(s)


def parse(fields):
    if set(fields)!=set(FORM) or any(type(v) is not str or len(v)>200 for v in fields.values()):
        raise ValueError("Use every field from the bounded prospective design form.")
    s={k:v.strip() for k,v in fields.items()}
    for k,n in (("label",80),("metric",120),("unit",80)):
        if not s[k] or len(s[k])>n or any(ord(c)<32 or ord(c)==127 for c in s[k]):
            raise ValueError("Provide concise plan name, binary metric and independent assignment unit.")
    treatments=tuple(v.strip() for v in s["treatments"].split(","))
    all_arms=(s["control"],*treatments)
    if (not 2<=len(all_arms)<=6 or len(set(all_arms))!=len(all_arms) or
        not all(ex.NAME.fullmatch(x) for x in all_arms)):
        raise ValueError("Use 2–6 distinct opaque arm labels including exactly one control.")
    s["treatments"]=",".join(treatments)
    a,b=limit_day(s["start"]),limit_day(s["fixed_look"])
    if not a<=b or (b-a).days>366:
        raise ValueError("The fixed-look date must be on or after the declared start, within 366 days.")
    if any(not ex.NUM.fullmatch(s[k]) for k in ("baseline","mde","alpha","power")):
        raise ValueError("Use bounded planning percentages.")
    p,d,alpha,power=(float(s[k])/100 for k in ("baseline","mde","alpha","power"))
    alt=s["alternative"]
    if (not .005<=p<=.995 or not .001<=d<=.75 or alpha not in (.01,.05,.1) or power not in (.8,.9)
        or alt not in ("less","greater","two-sided") or not ex.COUNT.fullmatch(s["budget"])
        or not 1<=int(s["budget"])<=ex.MAX_UNITS):
        raise ValueError("Use supported planning rates, an alternative, and an equal per-arm cap of 1–25,000.")
    return s,p,d,alpha,power,all_arms


def directions(alternative):
    return (1,-1) if alternative=="two-sided" else (1,) if alternative=="greater" else (-1,)


def modeled_power(n,p,d,adjusted_alpha,alternative):
    """Normal pooled-null/alternative variance check; min over prespecified directions."""
    outputs={}
    z=ex.NORM.inv_cdf(1-adjusted_alpha/(2 if alternative=="two-sided" else 1))
    for sign in directions(alternative):
        q=p+sign*d
        if not 0<q<1:
            raise ValueError("Chosen MDE leaves no valid rate for a stated alternative direction.")
        mid=(p+q)/2
        s0=sqrt(2*mid*(1-mid))
        s1=sqrt(p*(1-p)+q*(1-q))
        effect=sqrt(n)*d
        high=ex.NORM.cdf((effect-z*s0)/s1)
        low=ex.NORM.cdf((-effect-z*s0)/s1) if alternative=="two-sided" else 0.
        outputs[str(sign)]=min(1.,high+low)
    return min(outputs.values()),outputs


def required_n(target,p,d,alpha,alt):
    if modeled_power(ex.MAX_UNITS,p,d,alpha,alt)[0]<target:
        return None
    l,r=1,ex.MAX_UNITS
    while l<r:
        m=(l+r)//2
        if modeled_power(m,p,d,alpha,alt)[0]<target:
            l=m+1
        else:
            r=m
    return l


def detectable(n,target,p,alpha,alt):
    upper=min((1-p if d==1 else p) for d in directions(alt)) - 1e-9
    if modeled_power(n,p,upper,alpha,alt)[0]<target:
        return None
    low,high=0.,upper
    for _ in range(50):
        mid=(low+high)/2
        if modeled_power(n,p,mid,alpha,alt)[0]<target:
            low=mid
        else:
            high=mid
    return high


def compute(fields):
    s,p,d,alpha,power,arms=parse(fields)
    n=int(s["budget"])
    m=len(arms)-1
    per_alpha=alpha/m
    alt=s["alternative"]
    actual,alternatives=modeled_power(n,p,d,per_alpha,alt)
    target=required_n(power,p,d,per_alpha,alt)
    design=ex.planning(p,d,alt,alpha,power,m)
    return {
        "schema":METHOD,"settings":s,"arms":arms,"comparisons":m,"family_alpha":alpha,
        "adjusted_alpha":per_alpha,"approx_power_at_budget":actual,"power_by_direction":alternatives,
        "normal_formula_per_arm":design["per_arm"],"normal_power_search_per_arm":target,
        "budget_meets_modeled_power":actual>=power,"achievable_mde_at_budget":detectable(n,power,p,per_alpha,alt),
        "max_supported_aggregate_per_arm":ex.MAX_UNITS,
        "stopping":"One prespecified fixed look after the declared freeze date, only with the sample target and intact logging. If under-target or compromised, mark exploratory; no automatic extension or repeated significance checks.",
        "model":"Approximate per-comparison Gaussian power with equal arms and independent binary assignment units; Bonferroni-adjusted family tests. Not joint power, exact Fisher power, achieved power or verification of real randomization.",
    }


class Ledger:
    def __init__(self,directory):
        self.path=directory.resolve()/FILE

    def _open(self,create=False):
        if self.path.is_symlink() or (self.path.exists() and (not self.path.is_file() or self.path.stat().st_size>8*1024*1024)):
            raise ValueError("Prospective plan store is not a bounded regular local file.")
        if not self.path.exists():
            if not create:
                return None
            fd=os.open(self.path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            os.close(fd)
            try:
                with closing(sqlite3.connect(self.path)) as db,db:
                    db.execute("CREATE TABLE plan (id TEXT PRIMARY KEY, created TEXT NOT NULL, settings TEXT NOT NULL, proof TEXT NOT NULL) WITHOUT ROWID")
                    db.execute("PRAGMA user_version=1")
            except sqlite3.Error:
                raise ValueError("Could not initialize the prospective plan ledger.") from None
        db=sqlite3.connect(self.path,timeout=2)
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("PRAGMA user_version").fetchone()[0]!=1:
            db.close()
            raise ValueError("Unrecognized prospective plan ledger.")
        return db

    def index(self):
        db=self._open()
        if db is None:
            return []
        with closing(db):
            rows=db.execute("SELECT id,created,settings FROM plan ORDER BY created DESC,id LIMIT ?",(CAPACITY,)).fetchall()
        return [{"id":i,"created":utc,"settings":parse(json.loads(s))[0]} for i,utc,s in rows if HEX.fullmatch(i)]

    def save(self,fields):
        plan=compute(fields)
        s=plan["settings"]
        now=datetime.now(timezone.utc)
        if limit_day(s["start"])<=now.date():
            raise ValueError("For a prospective receipt, the declared window must start after today in UTC.")
        ident=hash_json({"settings":s,"implementation":METHOD})
        proof=hash_json(plan)
        with closing(self._open(create=True)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT id FROM plan WHERE id=?",(ident,)).fetchone():
                if db.execute("SELECT count(*) FROM plan").fetchone()[0]>=CAPACITY:
                    raise ValueError("The prospective history reached 120 plans. Use a new private directory.")
                db.execute("INSERT INTO plan VALUES(?,?,?,?)",(ident,now.isoformat(timespec="seconds"),canonical(s),proof))
        return self.reopen(ident)

    def reopen(self,ident):
        if not HEX.fullmatch(ident):
            raise ValueError("Choose a valid prospective plan ID.")
        db=self._open()
        if db is None:
            raise ValueError("No saved prospective design is available.")
        with closing(db):
            row=db.execute("SELECT created,settings,proof FROM plan WHERE id=?",(ident,)).fetchone()
        if not row:
            raise ValueError("Saved plan is not in this private ledger.")
        created,s,proof=row
        plan=compute(json.loads(s))
        if (not HEX.fullmatch(proof) or proof!=hash_json(plan) or
            hash_json({"settings":plan["settings"],"implementation":METHOD})!=ident or
            datetime.fromisoformat(created).date()>=limit_day(plan["settings"]["start"])):
            raise ValueError("Stored plan or calculation cannot be verified.")
        return {"id":ident,"created_utc":created,"calculation_sha":proof,"plan":plan}


def attach(record,result,*,as_of=None,observation=None):
    """Fail closed for changed metrics, family, settings or allocations."""
    s=record["plan"]["settings"]
    arms=result["arms"]
    family=result["family"]
    if (result["control"]!=s["control"] or result["metric"]!=s["metric"] or
        any(result[k]!=float(s[k])/100 for k in ("baseline","mde")) or
        result["plan"]["power"]!=float(s["power"])/100 or family["alpha"]!=float(s["alpha"])/100 or
        family["alternative"]!=s["alternative"] or set(arms)!=set(record["plan"]["arms"]) or
        any(abs(float(v["share_pct"])-100/len(arms))>0.05 for v in arms.values())):
        raise ValueError("Observed input does not match this saved plan's metric, arms, allocation or settings.")
    why="The prospective plan is preserved, but standard aggregate CSV cannot verify dates, conduct or pre-look traffic."
    day=as_of or datetime.now(timezone.utc).date()
    if day<limit_day(s["fixed_look"]):
        why="This analysis precedes the saved fixed-look date; it is exploratory."
    return {**result,"interpretation":"Exploratory","cautions":[*result["cautions"],why],
            "prospective_plan":{"id":record["id"],"settings":s,"calculation_sha":record["calculation_sha"],
                                "created_utc":record["created_utc"],"adherence_verified":False,
                                **({"checks":{"analysis_date_utc":day.isoformat(),
                                "fixed_look_reached_when_saved":day>=limit_day(s["fixed_look"]),
                                "declared_window_matches":(observation["history_start"],observation["history_end"])==(s["start"],s["fixed_look"]),
                                "each_arm_at_exact_planned_count":all(a["assigned"]==int(s["budget"]) for a in arms.values())}}
                                if observation is not None else {})}}
