"""Bounded known-truth operating characteristics, not live experiment evidence."""
from fractions import Fraction
from math import comb, expm1, fsum, log1p
import re

import experiment

FIELDS=("baseline","mde","alpha","arms","per_arm","alternative")
DEFAULT=dict(baseline="10",mde="8",alpha="5",arms="3",per_arm="180",alternative="two-sided")
MAX=240


def read(fields):
    if set(fields)!=set(FIELDS) or any(type(x) is not str or len(x)>12 for x in fields.values()):
        raise ValueError("Use the complete known-truth rehearsal form.")
    if any(not experiment.NUM.fullmatch(fields[k]) for k in ("baseline","mde","alpha")):
        raise ValueError("Use bounded percentage inputs.")
    if not re.fullmatch(r"[2-6]",fields["arms"]) or not re.fullmatch(r"[0-9]{1,3}",fields["per_arm"]):
        raise ValueError("Use 2–6 arms and 4–240 assigned units per arm.")
    arms,n=int(fields["arms"]),int(fields["per_arm"])
    p,d,alpha=(Fraction(fields[k])/100 for k in ("baseline","mde","alpha"))
    alt=fields["alternative"]
    if (not 4<=n<=MAX or not Fraction(1,200)<=p<=Fraction(199,200)
        or not Fraction(1,1000)<=d<=Fraction(3,4)
        or alpha not in (Fraction(1,100),Fraction(1,20),Fraction(1,10))
        or alt not in ("two-sided","less","greater") or not (p+d<1 or p-d>0)):
        raise ValueError("Choose valid rates, a supported direction and a bounded sample.")
    return n,arms,p,d,alpha,alt


def rejection_region(n,alpha,alt):
    """Exact integer-weight Fisher region, indexed by control and treatment successes."""
    choose=[comb(n,k) for k in range(n+1)]
    region=[bytearray(n+1) for _ in range(n+1)]
    for total in range(2*n+1):
        lo,hi=max(0,total-n),min(n,total)
        weights=[choose[t]*choose[total-t] for t in range(lo,hi+1)]
        cut=sum(weights)*alpha.numerator
        den=alpha.denominator
        if alt=="two-sided":
            grouped={}
            for w in weights:
                grouped[w]=grouped.get(w,0)+w
            partial={}
            cumulative=0
            for w,counted in sorted(grouped.items()):
                cumulative+=counted
                partial[w]=cumulative
            numerators=[partial[w] for w in weights]
        else:
            ordered=weights if alt=="less" else weights[::-1]
            numerators=[]
            cumulative=0
            for w in ordered:
                cumulative+=w
                numerators.append(cumulative)
            if alt=="greater":
                numerators.reverse()
        for k,numer in enumerate(numerators,lo):
            region[total-k][k]=int(numer*den<=cut)
    return region


def mass(n,p):
    p=float(p)
    bits=[comb(n,k)*p**k*(1-p)**(n-k) for k in range(n+1)]
    norm=fsum(bits)
    return [x/norm for x in bits]


def union(probs):
    return 1.0 if any(p>=1 for p in probs) else -expm1(fsum(log1p(-p) for p in probs))


def family_probabilities(region,n,p,truth,null_positions):
    control=mass(n,p)
    priors={q:mass(n,q) for q in set(truth)}
    any_flag,first_flag,false_flag=[],[],[]
    for weight,pattern in zip(control,region):
        conditional={q:min(1.,fsum(v for v,accepted_as_reject in zip(cells,pattern) if accepted_as_reject))
                     for q,cells in priors.items()}
        probs=[conditional[q] for q in truth]
        any_flag.append(weight*union(probs))
        first_flag.append(weight*probs[0])
        false_flag.append(weight*union([probs[i] for i in null_positions]))
    return {"any_threshold_crossing":fsum(any_flag),
            "first_treatment_threshold_crossing":fsum(first_flag),
            "any_true_null_threshold_crossing":fsum(false_flag)}


def report(fields):
    n,arms,p,d,alpha,alt=read(fields)
    region=rejection_region(n,alpha/(arms-1),alt)
    cases=[]
    for case,q in (("all-null",p),("first-increase",p+d),("first-decrease",p-d)):
        if not 0<q<1:
            continue
        truth=[q]+[p]*(arms-2)
        nulls=[i for i,v in enumerate(truth) if v==p]
        cases.append(dict(scenario=case,control_rate=float(p),treatment_rates=[float(v) for v in truth],
                          first_risk_difference=float(q-p),**family_probabilities(region,n,p,truth,nulls)))
    # Known zero within-stratum change, differing recruitment mix. Each outcome
    # is independently drawn after random sampling from its arm's differing mix.
    low,high=Fraction(4,100),Fraction(24,100)
    p0=(3*low+high)/4
    p1=(low+3*high)/4
    mixed=family_probabilities(region,n,p0,[p1]+[p0]*(arms-2),list(range(1,arms-1)))
    return {"schema":"m04.known-truth-rehearsal.v1","classification":"synthetic known-truth only",
            "settings":{k:fields[k] for k in FIELDS},"family_alpha":str(alpha),
            "per_contrast_alpha_exact":str(alpha/(arms-1)),"cases":cases,
            "composition_stress":{"lower_intent_rate":float(low),"higher_intent_rate":float(high),
                                  "control_higher_intent_share":.25,"first_treatment_higher_intent_share":.75,
                                  "control_raw_rate":float(p0),"first_treatment_raw_rate":float(p1),
                                  "first_treatment_raw_difference":float(p1-p0),
                                  "within_stratum_intervention_difference":0,
                                  "first_treatment_threshold_crossing":mixed["first_treatment_threshold_crossing"],
                                  "interpretation":"A threshold crossing may detect unequal measured rates, not a causal effect."},
            "method":"Exact integer Fisher rejection rules at adjusted alpha; numerical enumeration of independent Binomial counts conditional on their shared control.",
            "limits":"Bounded assumed independent, equally assigned binary units; no live traffic, effect recommendation, model, commercial forecast, or empirical calibration."}
