"""Known-truth rehearsal views for the M04 primary workbench."""
from html import escape

from rehearsal import DEFAULT, FIELDS


def form(page,error="",retained=None):
    vals={**DEFAULT,**{k:v for k,v in (retained or {}).items() if k in FIELDS and len(v)<=12}}
    notice=f'<p role="alert" tabindex="-1" autofocus class="error">{escape(error)}</p>' if error else ""
    options="".join(f'<option value="{k}"'+(' selected' if vals["alternative"]==k else '')+f'>{label}</option>'
                    for k,label in (("two-sided","Any difference"),("greater","Higher only"),("less","Lower only")))
    fields="".join(f'<div><label for="{k}">{label}</label><input id="{k}" name="{k}" value="{escape(vals[k])}" maxlength="12" required></div>'
                   for k,label in (("baseline","True baseline (%)"),("mde","True first-arm change (pp)"),
                    ("alpha","Family alpha (1, 5 or 10%)"),("arms","Arms including control (2–6)"),
                    ("per_arm","Assigned units per arm (4–240)")))
    return page("Known-truth rehearsal",f"""
<header><p class="eyebrow">M04 / Prospective design check</p><h1>Rehearse a known-truth experiment</h1>
<p>Inspect how the fixed-look test behaves under explicit fictional probabilities, not submitted or live outcomes.</p>
<a href="/design">Prospective planning</a> · <a href="/">Conversion workbench</a></header>
<form action="/rehearsal" method="post"><h2>Set a small exact design rehearsal</h2>{notice}
<div class="controls">{fields}<div><label for="alternative">Alternative</label><select name="alternative" id="alternative">{options}</select></div></div>
<p>All treatment tests share one control. The tool considers no difference and changes above or below the stated baseline if rates remain possible. It also displays a separate known-zero composition stress.</p>
<div class="buttons"><button name="output" value="view">Run design rehearsal</button><button name="output" value="json">Download rehearsal JSON</button></div>
<p>For larger planned samples use the normal approximation in Design before observation. This small sample audit is not an empirical evaluation or a replacement planning policy.</p></form>""")


def result(page,doc,export):
    s=doc["settings"]
    labels={"all-null":"All arms match the control","first-increase":"Only the first treatment increases",
            "first-decrease":"Only the first treatment decreases"}
    rows="".join(f'<tr><th scope="row">{labels[q["scenario"]]}</th><td>{q["first_risk_difference"]*100:+.2f} pp</td>'
                 f'<td>{q["any_threshold_crossing"]:.3%}</td><td>{q["first_treatment_threshold_crossing"]:.3%}</td>'
                 f'<td>{q["any_true_null_threshold_crossing"]:.3%}</td></tr>' for q in doc["cases"])
    cards="".join(f'<div class="card">{escape(labels[q["scenario"]])}<strong>'
                  f'{(q["any_threshold_crossing"] if q["scenario"]=="all-null" else q["first_treatment_threshold_crossing"]):.2%}</strong>'
                  f'<small>{"Any false threshold" if q["scenario"]=="all-null" else "First treatment crosses threshold"}</small></div>'
                  for q in doc["cases"])
    comp=doc["composition_stress"]
    return page("Known-truth rehearsal result",f"""
<header><p class="eyebrow">M04 / Assumed truth</p><h1>Known-truth design rehearsal</h1>
<p>Synthetic probabilities only · {int(s["per_arm"])} assigned per arm · {int(s["arms"])} arms · family alpha {escape(s["alpha"])}%</p>
<a href="/rehearsal">Change the rehearsal</a> · <a href="/design">Return to planning</a></header>
<section><h2>What crosses the threshold?</h2><div class="cards">{cards}</div>
<p id="rehearsal-table-help">Review the full table below. On a narrow screen, scroll within the table to see all columns.</p>
<div class="scroll rehearsal-table" role="region" tabindex="0" aria-label="Known-truth rejection probabilities" aria-describedby="rehearsal-table-help"><table>
<caption>Fixed-look probabilities under the stated synthetic model</caption><thead>
<tr><th scope="col">Assumed truth</th><th scope="col">True first-arm change</th><th scope="col">Any treatment</th>
<th scope="col">First treatment</th><th scope="col">Any genuinely null treatment</th></tr></thead><tbody>{rows}</tbody></table></div>
<p>{escape(doc["method"])} Per-contrast alpha = <code>{escape(doc["per_contrast_alpha_exact"])}</code>.</p>
<p>A zero for the null column can mean there are no remaining null arms. A one-sided test does not call the opposite sign a success.</p></section>
<section><h2>Composition imbalance: zero effect within either stratum</h2>
<p>The invented low/high-intent cells are {comp["lower_intent_rate"]:.0%} and {comp["higher_intent_rate"]:.0%} in either arm.
The high-intent mix is {comp["control_higher_intent_share"]:.0%} in control and {comp["first_treatment_higher_intent_share"]:.0%} in the first treatment.</p>
<p>Crude rates differ {comp["control_raw_rate"]:.0%} to {comp["first_treatment_raw_rate"]:.0%} although the modeled intervention effect is zero.
The first declared comparison crosses its threshold with probability <strong>{comp["first_treatment_threshold_crossing"]:.3%}</strong> under this assumed mix.</p>
<p>{escape(comp["interpretation"])} The alpha control applies to true statistical nulls under its assumptions, not unverified attribution.</p></section>
{export(doc,"M04-rehearsal.json")}<section><p>{escape(doc["limits"])}</p></section>""",script="/download.js")
