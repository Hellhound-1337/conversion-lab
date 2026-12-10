"""Transparent fixed-horizon analysis of 2–6 independent binary experiment arms."""
import csv
from decimal import Decimal
from hashlib import sha256
import io
from math import ceil, erfc, exp, fsum, lgamma, log, sqrt
from statistics import NormalDist
from pathlib import Path
import re

import lab

SCHEMA = ("arm","assigned","converted","planned_share_pct")
MAX_UNITS = 25_000
MAX_BYTES = 32*1024
MIN_ARMS,MAX_ARMS=2,6
DEMO = (Path(__file__).resolve().parent/"fixtures"/"forge-aggregate-demo.csv").read_bytes()
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}")
NUM = re.compile(r"[0-9]{1,3}(?:\.[0-9]{1,4})?")
COUNT = re.compile(r"[0-9]{1,5}")
NORM=NormalDist()


def reject(text):
    raise ValueError(text)


def parse(raw):
    if not raw or len(raw)>MAX_BYTES:
        reject("Choose a UTF-8 CSV at most 32 KiB.")
    r=csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
    if tuple(next(r,[]))!=SCHEMA:
        reject("Use the exact aggregate CSV headers shown on the form.")
    rows={}
    for line,entry in enumerate(r,1):
        if line>MAX_ARMS or len(entry)!=4:
            reject("Expected two to six arms, exactly one row per arm.")
        name,n,x,share=(s.strip() for s in entry)
        if not NAME.fullmatch(name):
            reject("Use a short opaque arm label without spaces or private information.")
        if name in rows:
            reject("Repeated arm label. Combine only valid independent units before importing.")
        if not COUNT.fullmatch(n) or not COUNT.fullmatch(x):
            reject("Use whole nonnegative counts, not rates or event-level data.")
        n,x=int(n),int(x)
        if not 1<=n<=MAX_UNITS or not 0<=x<=n:
            reject("Assigned must be 1–25,000 per arm and converted no larger than assigned.")
        if not NUM.fullmatch(share) or not 0<Decimal(share)<100:
            reject("Enter each prespecified allocation share as a positive percent under 100.")
        rows[name]={"assigned":n,"converted":x,"share_pct":Decimal(share)}
    if len(rows)<MIN_ARMS or sum(x["share_pct"] for x in rows.values())!=100:
        reject("Two to six planned shares must total exactly 100%.")
    return rows,sha256(raw).hexdigest()


def choose(n,k):
    return lgamma(n+1)-lgamma(k+1)-lgamma(n-k+1)


def fisher_log(x1,n1,x0,n0,alternative):
    """Exact conditional hypergeometric test, evaluated in log space."""
    successes=x1+x0
    lo,hi=max(0,successes-n0),min(n1,successes)
    if lo==hi:
        return 0.0
    def lnp(x):
        return choose(n1,x)+choose(n0,successes-x)
    observed=lnp(x1)
    logs=[]
    for k in range(lo,hi+1):
        p=lnp(k)
        if ((alternative=="greater" and k>=x1) or (alternative=="less" and k<=x1)
                or (alternative=="two-sided" and p<=observed+1e-9)):
            logs.append(p)
    denom=choose(n1+n0,successes)
    largest=max(logs)
    return min(0.,largest+log(fsum(exp(p-largest) for p in logs))-denom)


def fisher(x1,n1,x0,n0,alternative):
    return exp(fisher_log(x1,n1,x0,n0,alternative))


def chisq_sf(stat,df):
    """Chi-square survival for integer degrees of freedom, 1–5."""
    y=stat/2
    if y==0:
        return 1.0
    s=1.0 if df%2==0 else .5
    q=exp(-y) if df%2==0 else erfc(sqrt(y))
    while s<df/2:
        q+=exp(s*log(y)-y-lgamma(s+1))
        s+=1
    return min(1.,q)


def imbalance(arms):
    n=sum(a["assigned"] for a in arms.values())
    expected={k:n*float(a["share_pct"])/100 for k,a in arms.items()}
    if min(expected.values())<5:
        return {"status":"insufficient-expected-counts", "statistic":None,"p_value":None,"min_expected":min(expected.values())}
    stat=fsum((arms[k]["assigned"]-v)**2/v for k,v in expected.items())
    p=chisq_sf(stat,len(arms)-1)
    return {"status":"mismatch" if p<.01 else "not-detected", "statistic":stat,"p_value":p,"min_expected":min(expected.values())}


def planning(baseline,mde,alternative,alpha,power,family):
    per_alpha=alpha/family
    z=NORM.inv_cdf(1-per_alpha/(2 if alternative=="two-sided" else 1))
    zp=NORM.inv_cdf(power)
    directions=(1,-1) if alternative=="two-sided" else (1,) if alternative=="greater" else (-1,)
    candidates={}
    for d in directions:
        target=baseline+d*mde
        if not 0<target<1:
            continue
        mid=(baseline+target)/2
        n=((z*sqrt(2*mid*(1-mid))+zp*sqrt(baseline*(1-baseline)+target*(1-target)))/mde)**2
        candidates[str(d)]={"target":target,"per_arm":ceil(n)}
    if not candidates:
        reject("The decline/increase implied by the MDE is outside possible conversion rates.")
    return {"per_arm":max(q["per_arm"] for q in candidates.values()),"directions":candidates,
            "assumption":"equal-arm normal approximation for each treatment versus control; not achieved power"}


def difference(x,n,x0,n0,level):
    v,b=x/n,x0/n0
    z=NORM.inv_cdf((1+level)/2)
    l,h=lab.wilson(x,n,z)
    l0,h0=lab.wilson(x0,n0,z)
    estimate=v-b
    return estimate,[max(-1.,estimate-sqrt((v-l)**2+(h0-b)**2)), min(1.,estimate+sqrt((h-v)**2+(b-l0)**2))]


def report(raw, f):
    arms,digest=parse(raw)
    control=f["control"] or next(iter(arms))
    metric=f["metric"].strip()
    if (control not in arms or not metric or len(metric)>120 or any(ord(c)<32 or ord(c)==127 for c in metric)):
        reject("Choose a control from the CSV and a concise binary metric label.")
    if any(not NUM.fullmatch(f[k]) for k in ("baseline","mde","alpha","power")):
        reject("Use valid planning percentages.")
    baseline,mde,alpha,power=(float(f[key])/100 for key in ("baseline","mde","alpha","power"))
    if (not .005<=baseline<=.995 or not .001<=mde<=.75 or alpha not in (.01,.05,.1) or power not in (.8,.9)
        or f["alternative"] not in ("two-sided","greater","less") or f["source"] not in ("fictional","authorized-aggregate")
        or f["design"] not in ("exploratory","attested-fixed")):
        reject("Choose supported source, design, alternative and planning values.")
    family=len(arms)-1
    plan=planning(baseline,mde,f["alternative"],alpha,power,family)
    x0,n0=arms[control]["converted"],arms[control]["assigned"]
    level=1-alpha/family
    rr=imbalance(arms)
    cautions=[]
    if f["source"]=="fictional":
        cautions.append("Fictional counts never establish live or commercial performance.")
    if f["design"]!="attested-fixed":
        cautions.append("Prespecified randomization, independent units, and a single complete fixed look were not attested.")
    if rr["status"]!="not-detected":
        cautions.append("Expected-count or sample-ratio diagnostic blocks a confirmatory interpretation.")
    if any(a["assigned"]<plan["per_arm"] for a in arms.values()):
        cautions.append("At least one arm is below the equal-arm planning reference; achieved power is not established.")
    if max(a["share_pct"] for a in arms.values())-min(a["share_pct"] for a in arms.values())>Decimal("0.05"):
        cautions.append("Unequal planned allocation makes the equal-arm sample target a reference only; replan before inference.")
    results=[]
    for k,a in arms.items():
        if k==control:
            continue
        x,n=a["converted"],a["assigned"]
        delta,ci=difference(x,n,x0,n0,level)
        lp=fisher_log(x,n,x0,n0,f["alternative"])
        la=min(0.,lp+log(family))
        p,adj=exp(lp),exp(la)
        results.append({"arm":k,"risk_difference":delta,"interval":ci,"raw_p":p or None,"adjusted_p":adj or None,
                        "raw_log_p":lp,"adjusted_log_p":la,
                        "reject_at_family_alpha":la<=log(alpha),
                        "observed_relative_difference":delta/(x0/n0) if x0 else None})
    return {"schema":"m04.fixed-horizon.v1","source":f["source"],"input_sha256":digest,
            "control":control,"design_attestation":f["design"],"metric":metric,"baseline":baseline,"mde":mde,
            "family":{"method":"Bonferroni","comparisons":family,"alpha":alpha,"adjusted_alpha":alpha/family,
                      "p_definition":"conditional Fisher exact", "alternative":f["alternative"],
                      "interval_level_each":level,"interval_kind":"approximate two-sided Newcombe hybrid Wilson"},
            "plan":{**plan,"power":power},"imbalance":rr,"comparisons":results,
            "arms":{k:{**a,"share_pct":str(a["share_pct"]),"rate":a["converted"]/a["assigned"]} for k,a in arms.items()},
            "interpretation":"Exploratory" if cautions else "Eligible under the operator-declared fixed design",
            "cautions":cautions}
