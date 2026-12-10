"use strict";
(function () {
 const Z=1.959963984540054;
 const POWER={80:.8416212335729144,90:1.2815515655446004};
 const BASE=[
  {headline:"Plan your week in one place",lead:"Organize your priorities and keep the week in view.",cta:"Try the sample"},
  {headline:"Know what to do next, every morning",lead:"Open a ready-to-use weekly plan with three clear next steps.",cta:"See my sample plan"}
 ];
 function wilson(x,n) {
  const p=x/n,k=Z*Z/n, mid=(p+k/2)/(1+k), w=Z*Math.sqrt(p*(1-p)/n+k/(4*n))/(1+k);
  return [Math.max(0,mid-w),Math.min(1,mid+w)];
 }
 function compute(p) {
  if (p===null || typeof p!=="object" || !Array.isArray(p.creative) || p.creative.length!==2)
   throw new Error("Provide two fictional creative variants.");
  const creative=p.creative.map((variant)=>{
   if (!variant || typeof variant!=="object") throw new Error("Provide valid fictional copy.");
   const fields={};
   for (const [name,max] of [["headline",100],["lead",220],["cta",55]]) {
    if (typeof variant[name]!=="string" || !variant[name].trim() || variant[name].length>max ||
        /[\u0000-\u001f\u007f]/u.test(variant[name])) throw new Error("Each copy field must be nonblank and within its limit.");
    fields[name]=variant[name].trim();
   }
   return fields;
  });
  if (![p.baseline,p.target].every(x=>Number.isFinite(x)&&x>=.5&&x<=99.5) ||
      Math.abs(p.baseline-p.target)<.1-1e-9) throw new Error("Enter rates from 0.5% to 99.5% at least 0.1 pp apart.");
  if (![80,90].includes(p.power)) throw new Error("Choose 80% or 90% planning power.");
  if (!Array.isArray(p.arms)||p.arms.length!==2||!p.arms.every(a=>a&&Number.isInteger(a.n)&&a.n>=1&&a.n<=1000000&&
    Number.isInteger(a.x)&&a.x>=0&&a.x<=a.n)) throw new Error("Use 1–1,000,000 assignments per arm and conversions between zero and assigned.");
  const a=p.baseline/100,b=p.target/100,m=(a+b)/2, alpha=.05;
  const required=Math.ceil((Z*Math.sqrt(2*m*(1-m))+POWER[p.power]*Math.sqrt(a*(1-a)+b*(1-b)))**2/(b-a)**2);
  const [A,B]=p.arms.map(({n,x})=>({assigned:n,converted:x,rate:x/n}));
  const [la,ua]=wilson(A.converted,A.assigned),[lb,ub]=wilson(B.converted,B.assigned);
  const effect=B.rate-A.rate;
  const interval95=[Math.max(-1,effect-Math.hypot(B.rate-lb,ua-A.rate)),Math.min(1,effect+Math.hypot(ub-B.rate,A.rate-la))];
  const attained=A.assigned>=required&&B.assigned>=required;
  return {schema:"m04-counts-scenario/v1",scope:"Fictional authored counts only; not a randomized trial or live inference.",
          creative, declaration:{primary:"Absolute B minus A, all assigned units",baseline_percent:p.baseline,
          target_percent:p.target,alpha,power:p.power/100,allocation:"50/50 planning assumption",planned_per_arm:required},
          authored_counts:{A,B},descriptive:{difference:effect,newcombe_wilson_interval95:interval95,
          relative_lift:A.rate?B.rate/A.rate-1:null},
          planned_size_reached:attained, status:attained?"Planned counts reached; authored scenario only":"Exploratory: at least one arm is below plan",
          checks_not_performed:["no event sequence, cohort, SRM or randomization checks on authored counts","no optional stopping correction"],
          preview_events_included:false};
 }
 if (typeof module!=="undefined") module.exports={compute,BASE};
 if (typeof document==="undefined") return;
 const el=id=>document.getElementById(id);
 const creativeIds=[["work-head-a","work-lead-a","work-cta-a"],["work-head-b","work-lead-b","work-cta-b"]];
 const fieldNames=["headline","lead","cta"];
 let report=null, active=0, displayedCopy=BASE;
 const preview=()=>["headline","lead","cta"].forEach(name=>{el(name).textContent=displayedCopy[active][name];});
 el("pickA").addEventListener("click",()=>{active=0;preview();});
 el("pickB").addEventListener("click",()=>{active=1;preview();});
 const number=id=>el(id).value.trim()===""?NaN:el(id).valueAsNumber;
 const pp=x=>((x>=0?"+":"")+(x*100).toFixed(2)+" pp");
 const update=(event)=>{
  event.preventDefault();
  report=null;
  el("work-download").disabled=true;
  el("work-result").textContent="";
  el("work-error").textContent="";
  try {
   const p={creative:creativeIds.map(ids=>Object.fromEntries(ids.map((id,i)=>[fieldNames[i],el(id).value]))),
            baseline:number("work-base"),target:number("work-target"),power:Number(el("work-power").value),
            arms:[{n:number("work-na"),x:number("work-xa")},{n:number("work-nb"),x:number("work-xb")}]};
   report=compute(p);
  } catch (error) { el("work-error").textContent=error.message; el("work-error").focus(); return; }
  displayedCopy=report.creative;
  el(active?"pickB":"pickA").click();
  const {A,B}=report.authored_counts,d=report.descriptive;
  el("work-result").textContent=report.status+" | Plan: "+report.declaration.planned_per_arm.toLocaleString("en-US")+
   " assigned per arm | A: "+A.converted+"/"+A.assigned+" | B: "+B.converted+"/"+B.assigned+
   " | B − A: "+pp(d.difference)+" | 95% interval: "+d.newcombe_wilson_interval95.map(pp).join(" to ");
  el("work-download").disabled=false;
 };
 const form=el("work-form");
 form.addEventListener("submit",update);
 form.addEventListener("input",()=>{
  if (report) {
   report=null;
   el("work-download").disabled=true;
   el("work-result").textContent="Inputs changed. Run the scenario again before exporting.";
  }
 });
 el("work-download").addEventListener("click",()=>{
  if (!report) return;
  const path=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)+"\n"],{type:"application/json"}));
  const a=document.createElement("a");
  a.href=path;a.download="M04-authored-scenario.json";a.click();
  setTimeout(()=>URL.revokeObjectURL(path),1000);
 });
}());
