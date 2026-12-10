"""Offline synthetic speed and independent known-answer arithmetic check."""
from decimal import Decimal as D, localcontext
from fractions import Fraction
import hashlib,json,platform
from pathlib import Path
from statistics import median
from time import perf_counter
import lab

# Independent Decimal score formula using center=(x+z²/2)/(n+z²)
# and absolute count scale, combined via root sum of component squares.
def independent(a,na,b,nb):
    with localcontext() as c:
        c.prec=40
        z=D("1.959963984540054")
        z2=z*z
        parts=[]
        for x,n in ((a,na),(b,nb)):
            p=D(x)/n
            center=(D(x)+z2/2)/(D(n)+z2)
            width=z*((D(x)*(n-x)/n)+z2/4).sqrt()/(D(n)+z2)
            parts.append((p,center-width,center+width))
        (pa,la,ua),(pb,lb,ub)=parts
        return [float(pb-pa-((pb-lb)**2+(ua-pa)**2).sqrt()),
                float(pb-pa+((ub-pb)**2+(pa-la)**2).sqrt())]

rows=lab.simulate()
times=[]
for _ in range(6):
    start=perf_counter()
    report=lab.analyze(rows)
    times.append(round((perf_counter()-start)*1000,3))
times=times[1:]
d=report["cohorts"]["holdout"]
a,b=d["arms"]["A"],d["arms"]["B"]
aa,na,bb,nb=a["converted"],a["assigned"],b["converted"],b["assigned"]
exact=Fraction(bb,nb)-Fraction(aa,na)
ci=independent(aa,na,bb,nb)
got=d["comparison"]
err=max(abs(x-y) for x,y in zip(ci,got["ci95"]))
assert abs(got["effect"]-float(exact))<1e-15 and err<1e-14
result=dict(mode="offline generated event list; parsing and rendering excluded",input_rows=len(rows),
 fixture_sha256=hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(",",":")).encode()).hexdigest(),
 median_ms=median(times),samples_ms=times,reference_effect_fraction=str(exact),
 reference_newcombe_ci=ci,max_ci_component_error=err,python=platform.python_version(),platform=platform.platform())
Path("evidence/benchmark.json").write_text(json.dumps(result,indent=2)+"\n")
print(json.dumps(result,indent=2))
