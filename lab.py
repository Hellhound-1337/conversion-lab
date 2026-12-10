"""M04 offline fictional A/B experiment; no real traffic or tracking."""
import argparse, hashlib, json, re, sys
from collections import Counter, defaultdict
from html import escape
from math import ceil, erfc, sqrt
from pathlib import Path
from statistics import NormalDist

COHORTS = ("design","holdout")
ARMS = ("A","B")
STAGES = ("assignment","exposure","click","conversion")
PLAN = dict(population="All assigned synthetic units, intent-to-treat", experiment="offline-campaign-lab-v1",
 assignment="First 64 bits of SHA-256(m04:v1:assign:cohort:visitor); below 2^63 -> A.",
 outcome="One confirmation after exposure then click, within 24h of assignment",
 design_n=800, holdout_n=2600, window=86400, p_a=.10, p_b=.135, alpha=.05, power=.80, srm_p=.01,
 interval="Newcombe hybrid Wilson 95% interval, difference B minus A",
 split="Disjoint fixed IDs; holdout comparison not used to choose the landing-page copy.")
FIELDS = {"id","visitor","cohort","variant","event","second"}
TOKEN = re.compile(r"[a-zA-Z0-9_-]{1,60}")


def bits(key):
    return int.from_bytes(hashlib.sha256(key.encode("ascii")).digest()[:8],"big")


def assign(visitor, cohort):
    return "A" if bits(f"m04:v1:assign:{cohort}:{visitor}")<2**63 else "B"


def simulate():
    rows=[]
    for cohort in COHORTS:
        for i in range(PLAN[f"{cohort}_n"]):
            v=f"{cohort}-{i:05}"
            a=assign(v,cohort)
            def hit(action,p):
                return bits(f"m04:v1:outcome:{cohort}:{v}:{action}")/2**64 < p
            exposed=hit("expose",.91)
            clicked=exposed and hit("click",.40)
            converted=clicked and hit("confirm",PLAN[f"p_{a.lower()}"]/(.91*.40))
            for j,(event,on) in enumerate(zip(STAGES,(True,exposed,clicked,converted))):
                if on:
                    rows.append(dict(id=f"{v}-{event}",visitor=v,cohort=cohort,variant=a,event=event,second=100+j))
    return rows


def plan_per_arm():
    p,q=PLAN["p_a"],PLAN["p_b"]
    m=(p+q)/2
    z=NormalDist().inv_cdf(1-PLAN["alpha"]/2)
    zp=NormalDist().inv_cdf(PLAN["power"])
    return ceil((z*sqrt(2*m*(1-m))+zp*sqrt(p*(1-p)+q*(1-q)))**2/(q-p)**2)


def wilson(x,n,z):
    p=x/n
    k=z*z/n
    center=(p+k/2)/(1+k)
    half=z*sqrt(p*(1-p)/n+k/(4*n))/(1+k)
    return max(0.,center-half), min(1.,center+half)


def estimate(a,na,b,nb):
    if not na or not nb: return None
    z=NormalDist().inv_cdf(.975)
    pa,pb=a/na,b/nb
    la,ua=wilson(a,na,z); lb,ub=wilson(b,nb,z)
    d=pb-pa
    return dict(effect=d,ci95=[max(-1.,d-sqrt((pb-lb)**2+(ua-pa)**2)),
                                min(1.,d+sqrt((ub-pb)**2+(pa-la)**2))],
                relative_lift=(pb/pa-1) if pa else None)


def analyze(rows):
    if type(rows) is not list or len(rows)>40000:
        raise ValueError("expected an event list of at most 40,000 rows")
    quality=Counter(input_rows=len(rows),malformed_rows=0,duplicate_rows=0,conflicting_rows=0,
                    wrong_assignment_rows=0,orphan_rows=0,invalid_sequence_rows=0,used_rows=0)
    by_id=defaultdict(list)
    cohort_membership={}
    for r in rows:
        if (type(r) is not dict or r.keys()!=FIELDS or any(type(r[k]) is not str or not TOKEN.fullmatch(r[k]) for k in ("id","visitor"))
            or r["cohort"] not in COHORTS or r["variant"] not in ARMS or r["event"] not in STAGES
            or type(r["second"]) is not int or not 0<=r["second"]<=2**31):
            quality["malformed_rows"]+=1
            continue
        old_cohort=cohort_membership.setdefault(r["visitor"],r["cohort"])
        if old_cohort != r["cohort"]:
            raise ValueError("visitor IDs must not cross cohorts")
        by_id[r["id"]].append(r)
    sessions=defaultdict(list)
    for copies in by_id.values():
        if any(x!=copies[0] for x in copies[1:]):
            quality["conflicting_rows"]+=len(copies);continue
        quality["duplicate_rows"]+=len(copies)-1
        r=copies[0]
        if r["variant"]!=assign(r["visitor"],r["cohort"]):
            quality["wrong_assignment_rows"]+=1;continue
        sessions[(r["cohort"],r["visitor"])].append(r)
    totals={c:{a:dict(assigned=0,exposed=0,clicked=0,converted=0) for a in ARMS} for c in COHORTS}
    for (cohort,visitor), events in sessions.items():
        starts=[r for r in events if r["event"]=="assignment"]
        if not starts:
            quality["orphan_rows"]+=len(events);continue
        if len(starts)!=1:
            quality["invalid_sequence_rows"]+=len(events);continue
        start=starts[0]
        prev=start["second"]
        deadline=prev+PLAN["window"]
        a=totals[cohort][start["variant"]]
        a["assigned"]+=1
        used=1
        for stage,metric in zip(STAGES[1:],("exposed","clicked","converted")):
            possible=[r["second"] for r in events if r["event"]==stage and prev<r["second"]<=deadline]
            if not possible: break
            prev=min(possible)
            used+=1;a[metric]+=1
        quality["used_rows"]+=used
        quality["invalid_sequence_rows"]+=len(events)-used
    if quality["input_rows"]!=sum(v for k,v in quality.items() if k!="input_rows"):
        raise RuntimeError("event accounting does not reconcile")
    faults=any(quality[k] for k in quality if k not in ("input_rows","used_rows","duplicate_rows"))
    cohorts={}
    target=plan_per_arm()
    for cohort,t in totals.items():
        aa,bb=t["A"],t["B"]
        na,nb=aa["assigned"],bb["assigned"]
        n=na+nb
        p=erfc(abs(na-nb)/sqrt(2*n)) if n>=10 else None
        srm=p is not None and p<PLAN["srm_p"]
        ready=na>=target and nb>=target
        for arm in t.values(): arm["rate"]=arm["converted"]/arm["assigned"] if arm["assigned"] else None
        cohorts[cohort]=dict(arms=t,comparison=None if faults or srm else estimate(aa["converted"],na,bb["converted"],nb),
          allocation_p=p,sample_ratio_flag=srm,planned_n_reached=ready,status=
          "Withheld: integrity diagnostics" if faults else "Withheld: sample-ratio mismatch" if srm else
          "Exploratory design cohort" if cohort=="design" else "Exploratory: below planned sample" if not ready else
          "Fixed synthetic holdout; no commercial inference")
    return dict(mode="Simulated input only; not measured customer or business lift",plan=PLAN,planned_per_arm=target,
                cohorts=cohorts,quality=dict(quality))


def json_read(path):
    with path.open("rb") as f: raw=f.read(8*1024**2+1)
    if len(raw)>8*1024**2: raise ValueError("fixture exceeds 8 MiB")
    def unique(pairs):
        d={}
        for k,v in pairs:
            if k in d: raise ValueError("duplicate JSON key")
            d[k]=v
        return d
    def reject(x): raise ValueError(f"invalid JSON literal {x}")
    return json.loads(raw.decode(),object_pairs_hook=unique,parse_constant=reject)


def render(report):
    def pct(p): return "—" if p is None else f"{p:.2%}"
    def pp(p): return f"{100*p:+.2f} pp"
    cards=[]
    for cohort,c in report["cohorts"].items():
        rows=""
        for variant,a in c["arms"].items():
            cells=[variant,a["assigned"],a["exposed"],a["clicked"],a["converted"],pct(a["rate"])]
            rows+="<tr>"+"".join(f"<td>{escape(str(v))}</td>" for v in cells)+"</tr>"
        d=c["comparison"]
        measured=(f'B − A: <b>{pp(d["effect"])}</b> (95% interval: {pp(d["ci95"][0])} to {pp(d["ci95"][1])}); '
                  f'descriptive relative lift: {pct(d["relative_lift"])}.' if d else "Effect estimate not displayed.")
        test=c["allocation_p"]
        srm=f' · 50/50 allocation check p={test:.4f}' if test is not None else ""
        cards.append(f"""<section><h3>{cohort.title()} cohort</h3><p><strong>{c["status"]}</strong>{srm}</p>
<table><thead><tr><th>Variant</th><th>Assigned</th><th>Exposed</th><th>Clicked</th><th>Confirmed</th><th>ITT rate</th></tr></thead>
<tbody>{rows}</tbody></table><p>{measured}</p></section>""")
    q=" · ".join(f"{escape(k.replace('_',' '))}: <b>{v}</b>" for k,v in report["quality"].items())
    js=Path(__file__).with_name("preview.js").read_text()
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>M04 | Landing Page Conversion Lab</title>
<style>
*{{box-sizing:border-box}}body{{font:16px/1.5 system-ui;background:#ecf7f4;color:#173940;margin:0 auto;max-width:70rem;padding:1.2rem}}
header,section,details{{background:white;border:1px solid #bdd8d4;border-radius:14px;padding:1.1rem 1.4rem;margin:.85rem 0;overflow-x:auto}}
h1{{font-size:clamp(2rem,5vw,3.2rem);line-height:1.08;margin:.6rem 0}}h2,h3{{margin:.3rem 0}}button{{font:inherit;cursor:pointer;border:1px solid #164c47;
border-radius:.55rem;padding:.55rem .8rem;background:white;color:#164c47}}button[aria-pressed="true"],.primary{{background:#164c47;color:#fff}}label,p{{max-width:76ch}}
table{{border-collapse:collapse}}th,td{{text-align:left;padding:.47rem .85rem;border-bottom:1px solid #d2e7e4;white-space:nowrap}}
p.note{{background:#fff4d6;padding:.6rem .8rem;border-radius:.5rem}}small{{letter-spacing:.1em;font-weight:700;color:#36645d}}
[hidden]{{display:none!important}}summary{{font-weight:bold;cursor:pointer}}#sample{{border-left:.25rem solid #83b8a8;padding-left:1rem}}
button:focus-visible{{outline:3px solid #e78236;outline-offset:2px}}
</style><body>
<header><small>M04 / FICTIONAL LANDING PAGE / NO TRACKING</small>
<h1 id="headline">Plan your week in one place</h1><p id="lead">Organize your priorities and keep the week in view.</p>
<p><button id="pickA" type="button" aria-pressed="true">Preview variant A</button> <button id="pickB" type="button" aria-pressed="false">Preview variant B</button></p>
<button id="cta" class="primary" type="button">Try the sample</button>
<div id="sample" hidden><h2>Fictional Weekline sample plan</h2><ol><li>Pick the week's top priority.</li><li>Schedule a 25-minute work block.</li><li>Leave Friday open for review.</li></ol>
<button id="confirm" class="primary" type="button">Confirm mock activation</button>
<p id="done" tabindex="-1" hidden>Mock activation complete. Nothing was sent, stored or counted in the experiment.</p></div>
<p>In-memory preview only: <output id="trace" aria-live="polite">preview</output>. Reloading or switching variant clears this trace.</p>
<noscript>Preview interaction needs JavaScript; experiment evidence below remains readable.</noscript></header>
<h2>Conversion experiment</h2>
<p class="note">Simulated events only. No real traffic, tracking, customer data, or business-lift claims. Preview clicks never enter this report.</p>
{''.join(cards)}
<details><summary>Predeclared assumptions and quality accounting</summary>
<p>Primary denominator: all assigned synthetic visitors (ITT), not clickers or exposures. Primary conversion: one confirmation after exposure and click within 24 hours. Fixed disjoint holdout; no repeated significance checks. Planned sample size: {report["planned_per_arm"]:,} per arm (10% vs 13.5%, two-sided 5%, power 80%, normal approximation). Effect interval: Newcombe/Wilson.</p><p>{q}</p></details>
<script>{js}</script></body></html>"""


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synthetic-json",type=Path,help="optional local synthetic fixture, not real traffic")
    parser.add_argument("--output",type=Path,default=Path("out"))
    args=parser.parse_args(argv)
    try:
        rows=json_read(args.synthetic_json) if args.synthetic_json else simulate()
        result=analyze(rows)
        result["fixture_origin"]="Operator-supplied synthetic fixture" if args.synthetic_json else "Bundled deterministic generator"
        result["fixture_sha256"]=hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        paths=[args.output/"experiment.json",args.output/"index.html"]
        if args.synthetic_json and args.synthetic_json.resolve() in {p.resolve() for p in paths}:
            raise ValueError("would overwrite input")
        args.output.mkdir(parents=True,exist_ok=True)
        paths[0].write_text(json.dumps(result,indent=2)+"\n")
        paths[1].write_text(render(result))
        print(f"Saved {paths[1]} and {paths[0]} (synthetic-only)")
    except (OSError, ValueError, RecursionError, RuntimeError) as exc:
        print(f"M04: {exc}",file=sys.stderr);return 2
    return 0


if __name__=="__main__":
    raise SystemExit(main())
