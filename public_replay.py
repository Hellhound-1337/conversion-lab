"""Offline published-count replay; only independently documented factual aggregates."""
from html import escape
import experiment

COUNTS=b"arm,assigned,converted,planned_share_pct\nplacebo,11034,239,50\nactive,11037,139,50\n"
SOURCES={
    "Original final report, July 1989":"https://www.nejm.org/doi/abs/10.1056/NEJM198907203210301",
    "Study investigators: assignment totals and early stop":"https://phs.bwh.harvard.edu/phs1.htm",
    "VA teaching example: the same two aggregate rows":"https://www.epilepsy.va.gov/Statistics/Lecture_8.pdf#page=5",
}


def common_report():
    doc=experiment.report(COUNTS,dict(control="placebo",metric="Reported myocardial infarction (aggregate methods example)",
        baseline="2.2",mde="0.5",alpha="5",power="80",alternative="two-sided",
        design="exploratory",source="authorized-aggregate"))
    doc["published_source"]={"sources":SOURCES,"historical":True,"clinical_or_commercial_recommendation":False,
       "method_verified_by_counts_only":True,"fixed_look_adherence_verified":False,
       "limits":"Only published aggregate facts; not live visitor data, clinical advice, or the original trial estimator."}
    return doc


def replay():
    r=common_report()
    c=r["comparisons"][0]
    return {"scope":"Historical published randomized study; exploratory aggregate arithmetic only; not clinical advice",
            "sources":SOURCES,"data":"Four factual published counts; no article text, patient records or live traffic",
            "arms":{k:{field:x[field] for field in ("assigned","converted","rate")} for k,x in r["arms"].items()},
            "raw_risk_difference":c["risk_difference"],"approximate_newcombe_interval_naive":c["interval"],
            "source_sha256":r["input_sha256"],"randomized_as_reported":True,"fixed_look_adherence_verified":False,
            "limitations":"Early stopping, factorial assignment and varying follow-up are not modeled. This uses crude event fractions and an unadjusted approximate interval, not the paper's person-time analysis. The trial does not validate commercial workflows or justify medical decisions."}


def view(page):
    r=replay()
    rows=''.join(f'<tr><th scope="row">{escape(k)}</th><td>{v["assigned"]:,}</td><td>{v["converted"]:,}</td><td>{v["rate"]:.3%}</td></tr>' for k,v in r["arms"].items())
    refs=''.join(f'<li><a href="{href}">{escape(label)}</a></li>' for label,href in r["sources"].items())
    a,b=r["approximate_newcombe_interval_naive"]
    return page("Published randomized study",f'''<header><p class="eyebrow">M04 / Published evidence replay</p>
<h1>Physicians’ Health Study I</h1><p>Historical randomized study · crude aggregate arithmetic · exploratory only</p>
<a href="/">Back to experiment workbench</a></header><section><h2>Two published arm totals</h2>
<p>Confirmed myocardial infarctions in the published summary, divided by the number randomized.</p>
<div class="scroll" tabindex="0" role="region" aria-label="Published arm totals"><table>
<thead><tr><th scope="col">Arm</th><th scope="col">Assigned</th><th scope="col">Reported events</th><th scope="col">Crude event fraction</th></tr></thead>
<tbody>{rows}</tbody></table></div>
<p>Active minus placebo: <strong>{r["raw_risk_difference"]*100:+.3f} pp</strong>. Unadjusted approximate interval: {a*100:+.3f} to {b*100:+.3f} pp.</p>
<p>{escape(r["limitations"])}</p><p><a href="/public-study.json">Download source-linked aggregate JSON</a> · <a href="/published-analysis">Analyze these exact published counts in the common workbench</a></p>
<h2>Source verification</h2><ul>{refs}</ul><p>Only four published factual counts are encoded; no individual data, article content or payer/vendor contact.</p></section>''')
