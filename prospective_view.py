"""HTML views of the prospective mode inside the M04 primary app."""
from datetime import datetime, timedelta, timezone
from html import escape

COLOR="#5b4d8c"


def form(page, ledger=None, error=""):
    now=datetime.now(timezone.utc).date()
    alert=f'<p class="error" role="alert" tabindex="-1" autofocus>{escape(error)}</p>' if error else ""
    fields={
        "label":("Plan name","Launch copy experiment"),"metric":("Binary outcome","Completed sign-up"),
        "unit":("Independent assignment unit","Assigned visitor"),"control":("Control arm","control"),
        "treatments":("Treatment arm labels, comma separated","short-copy,new-layout"),
        "baseline":("Expected baseline (%)","10"),"mde":("Target minimum detectable effect (pp)","3.5"),
        "budget":("Maximum planned assigned units per arm","2000"),
    }
    inputs="".join(f'<div><label for="{k}">{label}</label><input id="{k}" name="{k}" value="{val}" maxlength="200" required></div>'
                   for k,(label,val) in fields.items())
    save='<button name="output" value="save">Freeze prospective plan</button>' if ledger else ""
    recorded=ledger.index() if ledger else []
    rows="".join(f"""<tr><th scope="row">{escape(e['settings']['label'])}</th><td>{e['settings']['start']} to {e['settings']['fixed_look']}</td>
<td>{escape(e['created'])}</td><td><form method="post" action="/plan-reopen">
<input name="id" type="hidden" value="{e['id']}"><button name="output" value="view">Reopen</button></form></td></tr>""" for e in recorded)
    index=(f"""<section><h2>Frozen prospective plans</h2><div class="scroll" tabindex="0" role="region" aria-label="Saved plans">
<table><thead><tr><th scope="col">Plan</th><th scope="col">Schedule</th><th scope="col">Saved UTC</th><th scope="col">Open</th></tr></thead>
<tbody>{rows}</tbody></table></div></section>""" if rows else "")
    enabled="Freeze saves only this design; no event counts or source data are needed." if ledger else "Start with the existing --history-dir option to save a plan privately."
    return page("Design Before Observation",f"""<header><p class="eyebrow">M04 / Prospective design</p><h1>Design before observation</h1>
<p>Choose the metric, arms, sample target and one fixed look before entering counts.</p><a href="/">Back to the primary workbench</a> · <a href="/rehearsal">Open the known-truth rehearsal</a></header>
<form method="post" action="/prospective">
<h2>Define a fixed-horizon experiment</h2>{alert}<div class="controls">{inputs}
<div><label for="alternative">Alternative</label><select name="alternative" id="alternative">
<option value="two-sided">Any difference</option><option value="greater">Treatment higher</option><option value="less">Treatment lower</option></select></div>
<div><label for="alpha">Family alpha</label><select name="alpha" id="alpha">
<option value="5">5%</option><option value="1">1%</option><option value="10">10%</option></select></div>
<div><label for="power">Target per-comparison power</label><select name="power" id="power">
<option value="80">80%</option><option value="90">90%</option></select></div>
<div><label for="start">Observation starts (UTC)</label><input id="start" name="start" type="date" value="{now+timedelta(days=1)}" required></div>
<div><label for="fixed_look">Single planned look (UTC)</label><input id="fixed_look" name="fixed_look" type="date" value="{now+timedelta(days=15)}" required></div>
</div><p>Assumes equal allocation, independent units and one binary intent-to-treat outcome.
The family is all specified treatments against one control, not extra metrics, nested looks or subgroup tests.
For a saved prospective plan, the start must be strictly after today in UTC.</p>
<div class="buttons"><button name="output" value="view">Calculate plan</button>
<button name="output" value="json">Download plan estimate</button>{save}</div>
<p>{enabled} No assignment, traffic collection, spending or messages are triggered.</p></form>{index}""")


def view(page, plan, record=None, *, saved=False):
    vals=plan["settings"]
    mde=plan["achievable_mde_at_budget"]
    n=plan["normal_power_search_per_arm"]
    blocks=("Not reached at supported sample size" if n is None else f"{n:,}")
    effect="Unavailable at this budget" if mde is None else f"{mde*100:.2f} pp"
    title=escape(vals["label"])
    sub=(f'<p><strong>{"Frozen prospective plan" if saved else "Exact saved plan verified"}</strong> · '
         f'<code>{record["id"]}</code> · created UTC {escape(record["created_utc"])}.</p>'
         f'<div class="buttons"><form action="/plan-reopen" method="post"><input type="hidden" name="id" value="{record["id"]}">'
         '<button name="output" value="json">Download exact plan receipt</button></form>'
         f'<form action="/plan-apply" method="post"><input type="hidden" name="id" value="{record["id"]}">'
         '<button>Use plan in analysis</button></form></div>') if record else '<p>Preview only; nothing has been saved.</p>'
    rehearsal_fields=dict(baseline=vals["baseline"],mde=vals["mde"],alpha=vals["alpha"],
                          alternative=vals["alternative"],arms=str(plan["comparisons"]+1),
                          per_arm=str(min(240,max(4,int(vals["budget"])))))
    rehearsal_inputs="".join(f'<input type="hidden" name="{k}" value="{escape(v,quote=True)}">' for k,v in rehearsal_fields.items())
    return page("Prospective Experiment Plan",f"""<header><p class="eyebrow">M04 / Prospective design</p><h1>{title}</h1>
<p>{escape(vals["metric"])} per {escape(vals["unit"])} · {plan["comparisons"]} prespecified treatment contrasts.</p><a href="/design">Edit or reopen prospective plans</a></header>
<section><h2>Planning at {int(vals["budget"]):,} assigned units per arm</h2>{sub}
<div class="cards">
<div class="card">Approx. power at planned budget<strong>{plan["approx_power_at_budget"]:.2%}</strong></div>
<div class="card">Modeled sample target per arm<strong>{blocks}</strong></div>
<div class="card">Approx. minimum detectable effect<br>at desired power<strong>{effect}</strong></div>
</div>
<p>Closed-form reference: {plan["normal_formula_per_arm"]:,} units per arm. Numerical search checks the exact minimum under the stated normal approximation, not the exact Fisher procedure. Target power is {float(vals["power"]):g}% per contrast, family alpha {plan["family_alpha"]:.0%}, per contrast {plan["adjusted_alpha"]:.2%}.</p>
</section><section><h2>Prespecified operating rule</h2><p>{vals["start"]} to {vals["fixed_look"]} UTC · distinct arms: {escape(", ".join(plan["arms"]))}.</p>
<p>{escape(plan["stopping"])}</p><p>{escape(plan["model"])}</p>
<p>A local frozen timestamp is not third-party preregistration or proof no one has seen the outcomes.</p></section>
<form method="post" action="/rehearsal"><h2>Check a bounded synthetic rehearsal</h2>
<p>Uses this design’s baseline, family, direction and change at a bounded sample size (4–240 per arm). Does not change the plan or store observations.</p>
{rehearsal_inputs}<button name="output" value="view">Rehearse under known truth</button></form>""")
