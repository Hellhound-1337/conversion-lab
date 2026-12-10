"""M04 local fixed-horizon A/B/n experiment workstation; no tracking or live traffic."""
import argparse
import csv
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sqlite3
from urllib.parse import parse_qs

import experiment
import experiment_history as history
import prospective
import public_replay
import rehearsal
import rehearsal_view
import prospective_view
import workstation

POLICY = ("default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; "
          "form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
LEGACY_POLICY = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                 "form-action 'none'; frame-ancestors 'none'; base-uri 'none'")
FIELDS={"mode","data","control","metric","baseline","mde","alpha","power","alternative","source","design","output"}
REQUEST_CAP=110_000
HISTORY_ROUTES={"/replay":{"scenario","output"},"/history-compare":{"left","right","output"}}
PLAN_ROUTES={"/prospective":set(prospective.FORM)|{"output"},"/plan-reopen":{"id","output"},"/plan-apply":{"id"}}
JS=b"""'use strict';
const pick=document.querySelector('#picker'), input=document.querySelector('#data'),
      mode=document.querySelector('#mode'), status=document.querySelector('#file-state');
pick.hidden=false;
pick.addEventListener('change', async () => {
  const selected=pick.files[0]; if(!selected) return;
  mode.value='upload'; input.value='';
  if(selected.size>32768){status.textContent='File exceeds the 32 KiB limit.';return;}
  try{
    const value=new TextDecoder('utf-8',{fatal:true}).decode(await selected.arrayBuffer());
    if(pick.files[0]===selected){input.value=value;status.textContent='CSV loaded locally.';}
  }catch(_){status.textContent='The CSV must use UTF-8.';}
});"""
REHEARSAL_NAMES=set(rehearsal.FIELDS)|{"output"}
DOWNLOAD=b"""'use strict';
const button=document.querySelector('#download-exact');
const source=document.querySelector('#report-bytes');
if(button && source){
  button.hidden=false;
  button.addEventListener('click',()=>{
    const url=URL.createObjectURL(new Blob([source.value],{type:'application/json'}));
    const a=document.createElement('a');
    a.href=url;
    a.download=button.dataset.filename;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
    document.querySelector('#download-note').textContent='The exact displayed report was sent to the local download control.';
  });
}
"""
CSS="""
[hidden]{display:none!important}
*{box-sizing:border-box}body{margin:auto;max-width:74rem;padding:clamp(.8rem,4vw,2rem);background:#f4f3fa;color:#221d35;font:1rem/1.5 system-ui}
header,section,form{margin-bottom:1rem;background:#fff;border:1px solid #bdb8d2;border-radius:1rem;padding:clamp(1rem,4vw,1.8rem)}
header{background:#26224b;color:#fff}header a{color:#e5dbff}
h1,h2,h3,p{margin:.3rem 0 .7rem;overflow-wrap:anywhere}h1{font-size:clamp(1.6rem,4vw,2.6rem);line-height:1.15}
.eyebrow{letter-spacing:.12em;text-transform:uppercase;font-size:.82rem;font-weight:650}
label{display:block;font-weight:700;margin-top:.65rem}
input,select,button,textarea{font:inherit;max-width:100%;border:1px solid #796da7;padding:.5rem;border-radius:.35rem}
textarea,input[type=file]{width:100%;min-width:0;display:block}button{color:#fff;background:#4d367f;font-weight:700;min-height:2.65rem}
button:focus-visible,input:focus-visible,textarea:focus-visible,select:focus-visible,a:focus-visible,.scroll:focus-visible{outline:3px solid #613c94;outline-offset:3px}
.controls{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,15rem),1fr));gap:0 1rem}
.buttons,.cards{display:flex;gap:.65rem;flex-wrap:wrap;margin:1rem 0}.card{flex:1 1 12rem;background:#f2eef9;border-radius:.65rem;padding:.8rem}
.card strong{display:block;font-size:1.3rem}.error{color:#882444;border-left:4px solid;padding:.45rem}
.scroll{overflow:auto;max-width:100%;margin-top:.6rem}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{padding:.55rem;text-align:left;border-bottom:1px solid #bdb8d2;overflow-wrap:anywhere}
caption{text-align:left;font-weight:700}.rehearsal-table table{min-width:36rem}.rehearsal-table th{overflow-wrap:normal}.rehearsal-table td{white-space:nowrap}.bar{display:grid;grid-template-columns:minmax(0,11rem) 1fr auto;gap:.5rem;align-items:center;margin:.35rem 0}
progress{width:100%;height:1rem;accent-color:#59428b}.bar small{overflow-wrap:anywhere}a{color:#553e82}
"""


def page(title,body,script=False):
    script_url="/workbench.js" if script is True else script
    script_tag=f'<script src="{escape(script_url,quote=True)}" defer></script>' if script_url else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)} · M04</title>
<style>{CSS}</style>{script_tag}</head><body><main>{body}</main></body></html>"""


def exact_export(doc,filename):
    payload=escape(json.dumps(doc,indent=2,allow_nan=False)+"\n",quote=True)
    return (f'<section><h2>Keep this exact result</h2><textarea id="report-bytes" hidden>{payload}</textarea>'
            f'<button id="download-exact" data-filename="{escape(filename,quote=True)}" type="button" hidden>Download exact shown JSON</button>'
            '<p id="download-note" role="status"></p><noscript><p>Use the previous form’s direct JSON output if local scripting is disabled.</p></noscript>'
            '<p>No new analysis, experiment, history write or publish operation is triggered.</p></section>')


def form(error="", history_enabled=False, linked=None, attempted=None):
    notice=f'<p role="alert" tabindex="-1" autofocus class="error">{escape(error)}</p>' if error else ""
    settings=linked["plan"]["settings"] if linked else {"metric":"Completed sign-up","control":"","baseline":"10","mde":"3.5","alpha":"5","power":"80","alternative":"two-sided"}
    attempted=attempted or {}
    mode=attempted.get("mode","demo")
    if not linked:
        settings={**settings,**{k:v for k,v in attempted.items() if k in settings and len(v)<=120}}
    selected=lambda k,v: " selected" if settings[k]==v else ""
    pick_mode=lambda v: " selected" if mode==v else ""
    locked=(f'<p>Applying saved design <strong>{escape(settings["label"])}</strong>; verified settings are required. Compare only the planned arms: {escape(", ".join(linked["plan"]["arms"]))}. This analysis remains exploratory because CSV cannot verify experiment conduct.</p><input type="hidden" name="plan_ref" value="{linked["id"]}">' if linked else "")
    meta = """
<h2>3 · Save a scenario to this local history (optional)</h2>
<div class="controls"><div><label for="history_group">Experiment ID</label><input name="history_group" id="history_group" maxlength="32"></div>
<div><label for="history_label">Scenario label</label><input name="history_label" id="history_label" maxlength="80"></div>
<div><label for="history_start">Observed from</label><input type="date" name="history_start" id="history_start"></div>
<div><label for="history_end">Observed through (inclusive)</label><input type="date" name="history_end" id="history_end"></div></div>
<p>Only the save button records that exact aggregate CSV and design. Dates and source are the operator's declarations, not authentication.</p>
""" if history_enabled else ""
    history_button='<button name="output" value="save">Analyze and save exact scenario</button>' if history_enabled else ""
    if linked and history_enabled:
        history_button='<button name="output" value="save">Save exactly with frozen plan</button>'
    history_nav='<p><a href="/history">Open saved experiment history</a></p>' if history_enabled else ""
    storage=("History is enabled only for explicitly saved scenarios; viewing or downloading a report does not write." if history_enabled
             else "The app stores nothing by default.")
    return page("Conversion Workbench",f"""
<header><p class="eyebrow">M04 / Conversion Experiments</p><h1>Conversion Workbench</h1>
<p>Compare binary outcomes across 2–6 arms under a declared fixed-look plan.</p>
<a href="/baseline">Open the original fictional landing page and event lab</a> · <a href="/design">Design before observation</a> · <a href="/rehearsal">Rehearse known truth</a> · <a href="/public-study">Replay a published randomized study</a>{history_nav}</header>
<form action="/analyze" method="post">
<h2>1 · Enter aggregate observations</h2>{notice}{locked}
<label for="mode">Input</label><select id="mode" name="mode"><option value="demo"{pick_mode("demo")}>Fictional three-arm demo</option>
<option value="upload"{pick_mode("upload")}>My authorized aggregate CSV</option></select>
<label for="picker">Load local CSV (optional)</label><input id="picker" type="file" accept=".csv,text/csv" hidden>
<p id="file-state" role="status"></p><label for="data">CSV text for uploads</label><textarea id="data" name="data" rows="4" spellcheck="false"></textarea>
<p>Exact header: <code>{','.join(experiment.SCHEMA)}</code>. 32 KiB max. One row per arm,
each with 1 to 25,000 assigned units and no visitor/event identifiers. Allocation shares must total 100%.
Enter total assigned eligible units; not sessions, views, or exposures unless independently assigned as such.</p>
<div class="controls">
<div><label for="control">Control arm (required for uploads)</label><input id="control" name="control" maxlength="32" aria-describedby="control-help" value="{escape(settings['control'])}"><p id="control-help">Choose the predeclared baseline arm by its exact CSV label. Reordering rows does not choose a control. The built-in demo uses <code>control</code> when blank.</p></div>
<div><label for="metric">Binary metric per assigned unit</label><input id="metric" name="metric" maxlength="120" value="{escape(settings['metric'])}" required></div>
<div><label for="source">CSV source type</label><select id="source" name="source"><option value="fictional">Fictional / test</option>
<option value="authorized-aggregate">Operator-authorized aggregate</option></select></div></div>
<h2>2 · Declare the analysis and plan</h2>
<div class="controls">
<div><label for="baseline">Planning baseline (%)</label><input id="baseline" name="baseline" value="{escape(settings['baseline'])}" maxlength="8" inputmode="decimal" required></div>
<div><label for="mde">Minimum detectable effect (percentage points)</label><input id="mde" name="mde" value="{escape(settings['mde'])}" maxlength="8" inputmode="decimal" required></div>
<div><label for="alternative">Prespecified alternative</label><select id="alternative" name="alternative">
<option value="two-sided"{selected("alternative","two-sided")}>Any difference</option><option value="greater"{selected("alternative","greater")}>Treatment higher</option><option value="less"{selected("alternative","less")}>Treatment lower</option></select></div>
<div><label for="alpha">Family alpha (%)</label><select id="alpha" name="alpha"><option value="5"{selected("alpha","5")}>5%</option><option value="1"{selected("alpha","1")}>1%</option><option value="10"{selected("alpha","10")}>10%</option></select></div>
<div><label for="power">Planning power (%)</label><select id="power" name="power"><option value="80"{selected("power","80")}>80%</option><option value="90"{selected("power","90")}>90%</option></select></div>
<div><label for="design">Design evidence</label><select id="design" name="design"><option value="exploratory">Exploratory or not verified</option>
<option value="attested-fixed">I attest a fixed, prespecified randomized design</option></select></div></div>
<p>Only attest a single fixed look on the exact prespecified metric/variants, random assignment, independent nonoverlapping units,
complete intent-to-treat outcomes and no unadjusted peeking. The app cannot verify those claims. Bonferroni covers only treatment-vs-control
contrasts for the selected metric, not additional metrics, subsets, looks or experiments.</p>
{meta}<div class="buttons"><button name="output" value="view">Analyze experiment</button><button name="output" value="json">Download decision JSON</button>{history_button}</div>
<p>Runs locally without accounts, traffic collection, deployment or publication. {storage}</p></form>""",True)


def pval(p):
    if p is None:return "Not evaluated"
    if p==0:return "Below numerical precision"
    return f"{p:.4g}"


def results(r):
    pp=lambda x:f"{x*100:+.2f} pp"
    a=r["family"]
    plan=r["plan"]
    rs=[]
    for x in r["comparisons"]:
        low,high=x["interval"]
        decision=("Threshold crossed (exploratory)" if r["cautions"] else "Threshold crossed") if x["reject_at_family_alpha"] else "Threshold not crossed"
        rs.append(f'<tr><th scope="row">{escape(x["arm"])}</th><td>{pp(x["risk_difference"])}</td>'
                  f'<td>{pp(low)} to {pp(high)}</td><td>{pval(x["raw_p"]) if x["raw_p"] is not None else "Below numerical precision"}</td><td>{pval(x["adjusted_p"]) if x["adjusted_p"] is not None else "Below numerical precision"}</td><td>{decision}</td></tr>')
    rate_rows=[]
    count_rows=[]
    # Rate bars have a zero baseline and use a common 100% scale.
    for k,x in r["arms"].items():
        label=escape(k)+(" (control)" if k==r["control"] else "")
        rate=f'{x["rate"]:.2%}'
        rate_rows.append(f'<div class="bar"><small>{label}</small><progress aria-label="{label} rate" max="1" value="{x["rate"]}"></progress><span>{rate}</span></div>')
        count_rows.append(f'<tr><th scope="row">{label}</th><td>{x["assigned"]:,}</td>'
                          f'<td>{x["converted"]:,}</td><td>{rate}</td><td>{x["share_pct"]}%</td></tr>')
    cautions="".join(f'<li>{escape(x)}</li>' for x in r["cautions"])
    allocation=r["imbalance"]
    source="Fictional observations" if r["source"]=="fictional" else "Operator-authorized aggregate (asserted)"
    public=r.get("published_source")
    if public:
        source="Historical published aggregate · methods only"
    authority=('<section><h2>Published evidence boundary</h2><p>Original study: '
               '<a href="https://phs.bwh.harvard.edu/phs1.htm" rel="noopener noreferrer">investigators and scope</a>. '
               'This is not a marketing result or medical guidance. The original included early stopping and unequal follow-up; this report only compares crude event fractions.</p>'
               '<p>The exact authorized public facts are four aggregate counts. No participant information is included.</p>'
               '<a href="/public-study">Review source receipts</a></section>') if public else ""
    comparison={"two-sided":"Any difference","greater":"Treatment higher","less":"Treatment lower"}[a["alternative"]]
    attachment=r.get("prospective_plan")
    receipt=(f'<p>Applied prospective plan: <code>{attachment["id"]}</code>. Declared fixed look {attachment["settings"]["fixed_look"]}; adherence is not verified.</p>' if attachment else "")
    checks=attachment.get("checks") if attachment else None
    if checks:
        yes=lambda value: "yes" if value else "no"
        receipt+=(f'<p>When saved ({checks["analysis_date_utc"]} UTC): fixed-look date reached: <strong>{yes(checks["fixed_look_reached_when_saved"])}</strong>; '
                  f'declared window matches: <strong>{yes(checks["declared_window_matches"])}</strong>; '
                  f'each arm at exact planned count: <strong>{yes(checks["each_arm_at_exact_planned_count"])}</strong>.</p>'
                  '<p>Consistency checks are not audit evidence. Aggregate counts cannot establish timing, eligibility, logging, randomization or no earlier looks.</p>')
    caveat=("<ul>"+cautions+"</ul>" if cautions else "<p>Design eligibility is an operator assertion, not verification or certification of causal effect.</p>")
    return page("Decision Report",f"""
<header><p class="eyebrow">M04 / Local decision report</p><h1>{escape(r["metric"])}</h1>
<p>{source} · {comparison} · {a["comparisons"]} treatment-to-control comparisons.</p>
<p>Reference arm: <strong>{escape(r["control"])}</strong>. Absolute effects are each treatment rate minus this reference rate.</p><a href="/">Analyze a new input</a></header>
<section><h2>{escape(r["interpretation"])}</h2>{caveat}{receipt}
<div class="cards"><div class="card">Approximate equal-arm sample target<strong>{plan["per_arm"]:,} per arm</strong></div>
<div class="card">Declared baseline / MDE<strong>{r["baseline"]:.2%} / {pp(r["mde"])}</strong></div>
<div class="card">Sample-ratio diagnostic<strong>{pval(allocation["p_value"])}</strong>{escape(allocation["status"].replace("-"," "))}</div></div>
<p>Sample planning: {plan["power"]:.0%} target power using a normal approximation and the corrected alpha.
The separate allocation diagnostic uses chi-square with p&lt;0.01 a mismatch flag and withholds a p-value if expected count is below five.
Neither check establishes that assignment or the logging pipeline was valid.</p></section>
<section><h2>{"Historical reported events and counts" if public else "Conversion rates and counts"}</h2>{''.join(rate_rows)}
<div class="scroll" role="region" tabindex="0" aria-label="Aggregate arms"><table><caption>{"Reported events divided by the published assignments" if public else "Converted divided by assigned"}</caption>
<thead><tr><th scope="col">Arm</th><th scope="col">Assigned</th><th scope="col">{"Reported events" if public else "Converted"}</th><th scope="col">Rate</th><th scope="col">Planned allocation</th></tr></thead><tbody>{''.join(count_rows)}</tbody></table></div></section>
<section><h2>Effects against control</h2>
<div class="scroll" role="region" tabindex="0" aria-label="Fixed horizon effect comparisons"><table><caption>Absolute risk difference and multiplicity</caption>
<thead><tr><th scope="col">Treatment</th><th scope="col">Difference</th><th scope="col">Approx. {a["interval_level_each"]:.1%} interval</th>
<th scope="col">Fisher p</th><th scope="col">Adjusted p</th><th scope="col">Decision</th></tr></thead><tbody>{''.join(rs)}</tbody></table></div>
<p>Bonferroni at family alpha {a["alpha"]:.0%}; tests use the prespecified alternative.
Intervals are approximate two-sided Newcombe intervals at the Bonferroni-adjusted confidence level per contrast,
regardless of the testing alternative. They are descriptive uncertainty and not the inversion of the exact test.
A threshold is not practical importance, causality or measured commercial lift.</p>
<p>SHA-256 of local input: <code>{r["input_sha256"]}</code>.</p></section>
{authority}<section><h2>Allowed decision</h2><p>{'Record or investigate the observed difference as exploratory; do not present it as verified lift.' if r["cautions"] else 'Record a conditional test result under your stated design. The app cannot confirm the design from counts or choose an operational action.'}
No variant rollout or traffic action is offered.</p></section>{exact_export(r,"M04-decision.json")}""",script="/download.js")


def history_page(store,error=""):
    entries=store.listing()
    notice=f'<p class="error" role="alert">{escape(error)}</p>' if error else ""
    def option(entry):
        label = escape(entry["history_label"]+" / "+entry["history_group"]+" / "+entry["history_start"])
        return f'<option value="{entry["id"]}">{label}</option>'
    options="".join(option(e) for e in entries)
    rows="".join(f"""<tr><th scope="row">{escape(e['history_label'])}</th><td>{escape(e['history_group'])}</td>
<td>{e['history_start']} to {e['history_end']}</td><td>{escape(e['recorded_utc'])}</td><td>
<form method="post" action="/replay"><input name="scenario" value="{e['id']}" type="hidden">
<button name="output" value="view">Replay</button>
<button name="output" value="json">Decision JSON</button></form></td></tr>""" for e in entries)
    comparison=(f"""<form method="post" action="/history-compare"><h2>Compare compatible saved scenarios</h2>
<div class="controls"><div><label for="left">First saved scenario</label><select name="left" id="left">{options}</select></div>
<div><label for="right">Second saved scenario</label><select name="right" id="right">{options}</select></div></div>
<p>Requires the same experiment, source label, exact metric and design settings with disjoint observation dates. It also requires at least one changed aggregate arm count. Identical snapshots can still be replayed separately.
Changed counts and disjoint date labels do not establish independent observations; this view produces no cross-run inference.</p>
<div class="buttons"><button name="output" value="view">Compare scenarios</button><button name="output" value="json">Download comparison JSON</button></div></form>""" if len(entries)>1 else "")
    listing=(f"""<div class="scroll" role="region" tabindex="0" aria-label="Saved experiments"><table>
<caption>Saved inputs and decisions (most recent first)</caption><thead><tr><th scope="col">Scenario</th><th scope="col">Experiment ID</th>
<th scope="col">Declared window</th><th scope="col">Saved UTC</th><th scope="col">Replay</th></tr></thead><tbody>{rows}</tbody></table></div>"""
        if entries else "<p>No saved scenarios in this approved directory.</p>")
    return page("Experiment history",f"""<header><p class="eyebrow">M04 / Private local history</p><h1>Experiment history</h1>
<p>Explicitly saved scenarios retain exact aggregate inputs and reproducible design settings, not visitor records.</p><a href="/">Back to analysis</a></header>
<section>{notice}{listing}</section>{comparison}""")


def replay_page(record,new=False):
    r=record["result"]
    meta=record["meta"]
    box=f"""<section><h2>{'Scenario saved' if new else 'Exact replay verified'}</h2>
<p>{escape(meta["history_label"])} · {escape(meta["history_group"])} · {meta["history_start"]} through {meta["history_end"]} (operator-declared).</p>
<p>The exact input CSV and design were recomputed and matched the stored decision in {escape(record["implementation"])}.
This is a replay of the original result, not fresh evidence. Inference status is preserved below.</p>
<p>Scenario ID: <code>{record["id"]}</code></p><p>Decision digest: <code>{record["decision_sha"]}</code></p>
<a href="/history">Open experiment history</a></section>"""
    return results(r).replace("</header>","</header>"+box,1)


def comparison_page(doc):
    a,b=doc["prior"],doc["current"]
    rows="".join(f'<tr><th scope="row">{escape(row["arm"])}</th><td>{row["prior_rate"]:.2%}</td>'
        f'<td>{row["current_rate"]:.2%}</td><td>{row["change"]*100:+.2f} pp</td></tr>' for row in doc["arms"])
    return page("Saved scenario comparison",f"""<header><p class="eyebrow">M04 / Private local history</p>
<h1>Saved scenario comparison</h1><p>Exploratory descriptive comparison only</p><a href="/history">Back to saved history</a></header>
<section><h2>{escape(a["result"]["metric"])}</h2>
<p>{escape(a["meta"]["history_label"])} ({a["meta"]["history_start"]} through {a["meta"]["history_end"]})
vs {escape(b["meta"]["history_label"])} ({b["meta"]["history_start"]} through {b["meta"]["history_end"]}).</p>
<p>Compatible design settings and both exact individual replays verified. This does not establish disjoint users; no p-values or causal conclusions are computed across windows.</p>
<div class="scroll" role="region" tabindex="0" aria-label="Saved scenario rates"><table><caption>Observed conversion rates without inferential comparison</caption>
<thead><tr><th scope="col">Arm</th><th scope="col">Earlier window</th><th scope="col">Later window</th><th scope="col">Observed difference</th></tr></thead>
<tbody>{rows}</tbody></table></div></section>""")


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.request.settimeout(6)

    def log_message(self,*_):
        pass

    def reply(self,status,content,mime="text/html; charset=utf-8",filename=None,legacy=False):
        raw=content if isinstance(content,bytes) else content.encode()
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Security-Policy",LEGACY_POLICY if legacy else POLICY)
        self.send_header("X-Content-Type-Options","nosniff")
        if filename:
            self.send_header("Content-Disposition",f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(raw)

    def allowed(self):
        host=f"127.0.0.1:{self.server.server_port}"
        if (self.headers.get_all("Host")!=[host] or
            (self.headers.get_all("Origin") or []) not in ([],[f"http://{host}"]) or
            self.headers.get("Sec-Fetch-Site")=="cross-site"):
            self.reply(403,"Use the exact local address. Cross-site access is denied.")
            return False
        return True

    def do_GET(self):
        if not self.allowed():return
        if self.path=="/":
            self.reply(200,form(history_enabled=bool(self.server.history)))
        elif self.path=="/design":
            try:self.reply(200,prospective_view.form(page,self.server.plans))
            except (ValueError,sqlite3.Error):self.reply(422,prospective_view.form(page,error="Stored plans could not be read."))
        elif self.path=="/history" and self.server.history:
            try:self.reply(200,history_page(self.server.history))
            except (ValueError,sqlite3.Error):self.reply(422,form("Local history could not be read.",history_enabled=True))
        elif self.path in ("/public-study","/public-study.json"):
            self.reply(200,public_replay.view(page) if self.path=="/public-study" else json.dumps(public_replay.replay(),allow_nan=False,indent=2)+"\n",
                       **({} if self.path=="/public-study" else {"mime":"application/json; charset=utf-8","filename":"M04-public-study.json"}))
        elif self.path in ("/published-analysis","/published-analysis.json"):
            r=public_replay.common_report()
            if self.path.endswith(".json"):
                self.reply(200,json.dumps(r,indent=2,allow_nan=False)+"\n","application/json; charset=utf-8","M04-decision.json")
            else:
                self.reply(200,results(r))
        elif self.path=="/rehearsal":
            self.reply(200,rehearsal_view.form(page))
        elif self.path=="/download.js":
            self.reply(200,DOWNLOAD,"text/javascript; charset=utf-8")
        elif self.path=="/baseline":
            self.reply(200,workstation.render(),legacy=True)
        elif self.path=="/workbench.js":
            self.reply(200,JS,"text/javascript; charset=utf-8")
        else:
            self.reply(404,"Not found.")

    def do_POST(self):
        if not self.allowed():return
        store=self.server.history
        plans=self.server.plans
        if self.path not in ("/analyze","/rehearsal") and self.path not in PLAN_ROUTES and (self.path not in HISTORY_ROUTES or not store):
            self.reply(404,"Not found.")
            return
        lengths=self.headers.get_all("Content-Length") or []
        if (self.headers.get_content_type()!="application/x-www-form-urlencoded" or len(lengths)!=1 or
            not lengths[0].isascii() or not lengths[0].isdigit() or len(lengths[0])>7 or
            self.headers.get("Transfer-Encoding") or self.headers.get("Content-Encoding")):
            self.reply(415,"Expected the local HTML form.")
            return
        size=int(lengths[0])
        if size>(REQUEST_CAP if self.path=="/analyze" else 8192 if self.path in ("/prospective","/rehearsal") else 512):
            self.reply(413,"Input exceeds the local request limit.")
            return
        linked=None
        f={}
        try:
            b=self.rfile.read(size)
            if len(b)!=size:
                experiment.reject("Incomplete request.")
            accepted=FIELDS|set(history.META_FIELDS)|{"plan_ref"} if self.path=="/analyze" else (REHEARSAL_NAMES if self.path=="/rehearsal" else PLAN_ROUTES.get(self.path) or HISTORY_ROUTES[self.path])
            p=parse_qs(b.decode("ascii"),keep_blank_values=True,strict_parsing=True,
                       max_num_fields=len(accepted),encoding="utf-8",errors="strict")
            required=FIELDS if self.path=="/analyze" else accepted
            if not required<=set(p)<=accepted or any(len(v)!=1 for v in p.values()):
                experiment.reject("Use exactly the supplied form fields.")
            f={k:v[0] for k,v in p.items()}
            if self.path=="/rehearsal":
                if f["output"] not in ("view","json"):
                    experiment.reject("Choose a supported rehearsal output.")
                r=rehearsal.report({k:f[k] for k in rehearsal.FIELDS})
                if f["output"]=="json":
                    self.reply(200,json.dumps(r,indent=2,allow_nan=False)+"\n","application/json; charset=utf-8","M04-rehearsal.json")
                else:
                    self.reply(200,rehearsal_view.result(page,r,exact_export))
                return
            if self.path in PLAN_ROUTES:
                output=f.get("output","view")
                if output not in ("view","save","json") or output=="save" and self.path!="/prospective":
                    experiment.reject("Unsupported prospective output.")
                if self.path=="/prospective":
                    fields={k:f[k] for k in prospective.FORM}
                    plan=prospective.compute(fields)
                    record=None
                    if output=="save":
                        if not plans:
                            experiment.reject("Enable private history to freeze a prospective plan.")
                        record=plans.save(fields)
                else:
                    if not plans:
                        experiment.reject("No private prospective ledger is enabled.")
                    record=plans.reopen(f["id"])
                    plan=record["plan"]
                    if self.path=="/plan-apply":
                        self.reply(200,form(history_enabled=bool(store),linked=record))
                        return
                if output=="json":
                    self.reply(200,json.dumps(record or plan,indent=2,allow_nan=False)+"\n",
                               "application/json; charset=utf-8","M04-prospective-plan.json")
                else:
                    self.reply(200,prospective_view.view(page,plan,record,saved=(output=="save")))
                return
            if self.path in HISTORY_ROUTES:
                if f["output"] not in ("view","json"):
                    experiment.reject("Choose a supported history output.")
                replay=self.path=="/replay"
                doc=(store.replay(f["scenario"],ledger=plans) if replay else
                     history.compare(store.replay(f["left"],ledger=plans),store.replay(f["right"],ledger=plans)))
                if f["output"]=="json":
                    self.reply(200,json.dumps(doc,indent=2,allow_nan=False)+"\n","application/json; charset=utf-8",
                               "M04-replayed-decision.json" if replay else "M04-history-comparison.json")
                else:
                    self.reply(200,replay_page(doc) if replay else comparison_page(doc))
                return
            if f["mode"] not in ("demo","upload") or f["output"] not in ("view","json","save"):
                experiment.reject("Choose a supported analysis or export.")
            if f["mode"]=="demo":
                if f["data"].strip():
                    experiment.reject("Select My authorized aggregate CSV or clear the pasted data; the demo will not replace it.")
                f["source"]="fictional"
                f["control"]=f["control"] or "control"
                raw=experiment.DEMO
            else:
                if not f["control"].strip():
                    experiment.reject("Enter the exact predeclared control arm label and reattach your CSV. Uploaded row order never selects a control.")
                raw=f["data"].encode()
            if f.get("plan_ref"):
                if not plans:experiment.reject("The original frozen plan ledger is unavailable.")
                linked=plans.reopen(f["plan_ref"])
            r=experiment.report(raw,f)
            if linked:r=prospective.attach(linked,r)
            if f["output"]=="save":
                if not store:
                    experiment.reject("Local experiment history was not enabled at launch.")
                meta={k:f[k] for k in history.META_FIELDS if k in f}
                sid=store.save(meta,f,raw,r,plan_id=f.get("plan_ref"),ledger=plans)
                self.reply(200,replay_page(store.replay(sid,ledger=plans),new=True))
            elif f["output"]=="json":
                self.reply(200,json.dumps(r,indent=2,allow_nan=False)+"\n","application/json; charset=utf-8","M04-decision.json")
            else:
                self.reply(200,results(r))
        except (UnicodeError,csv.Error):
            self.reply(422,form("Check the UTF-8 CSV and local form syntax.",history_enabled=bool(store)))
        except ValueError as exc:
            if self.path=="/rehearsal":
                body=rehearsal_view.form(page,str(exc),f)
            elif self.path in PLAN_ROUTES:
                try: body=prospective_view.form(page,plans,str(exc))
                except (ValueError,sqlite3.Error): body=prospective_view.form(page,error=str(exc))
            elif self.path in HISTORY_ROUTES:
                try: body=history_page(store,str(exc))
                except (ValueError,sqlite3.Error): body=form("Local history could not be read.",history_enabled=True)
            else:
                body=form(str(exc),history_enabled=bool(store),linked=linked,attempted=f)
            self.reply(422,body)
        except (sqlite3.Error,TypeError,KeyError):
            self.reply(422,form("Local history integrity check failed.",history_enabled=bool(store)))
        except (OSError,TimeoutError):
            return


def server(port,store=None,plans=None):
    s=HTTPServer(("127.0.0.1",port),Handler)
    s.history=store
    s.plans=plans
    return s


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port",type=int,default=0)
    p.add_argument("--history-dir",type=Path,help="Opt in to a local history in an existing approved directory")
    a=p.parse_args()
    if not 0<=a.port<=65535:p.error("Invalid local port.")
    try:store=history.History(a.history_dir) if a.history_dir else None
    except (ValueError,OSError,sqlite3.Error):p.exit(2,"Could not open the opted-in local history. Use an existing private writable directory.\n")
    plans=prospective.Ledger(a.history_dir) if a.history_dir else None
    with server(a.port,store,plans) as s:
        print(f"Open http://127.0.0.1:{s.server_port}/ (Ctrl+C stops)",flush=True)
        try:s.serve_forever()
        except KeyboardInterrupt:pass


if __name__=="__main__":
    main()
