"use strict";
const copy = Object.freeze({
 A:Object.freeze({headline:"Plan your week in one place",lead:"Organize your priorities and keep the week in view.",cta:"Try the sample"}),
 B:Object.freeze({headline:"Know what to do next, every morning",lead:"Open a ready-to-use weekly plan with three clear next steps.",cta:"See my sample plan"})
});
function select(variant){
 if(!Object.hasOwn(copy,variant)) throw new Error("Unknown preview variant");
 return {variant,stage:"view",trace:["preview"]};
}
function advance(state,action){
 if(state.stage==="view" && action==="click")
  return {...state,stage:"open",trace:[...state.trace,"cta_click"]};
 if(state.stage==="open" && action==="confirm")
  return {...state,stage:"done",trace:[...state.trace,"mock_confirmation"]};
 return state;
}
if(typeof module!=="undefined"){module.exports={copy,select,advance};}
if(typeof document!=="undefined"){
 let state=select("A");
 const el=id=>document.getElementById(id);
 const draw=()=>{
  const c=copy[state.variant];
  el("headline").textContent=c.headline;
  el("lead").textContent=c.lead;
  el("cta").textContent=c.cta;
  el("cta").hidden=state.stage!=="view";
  el("sample").hidden=state.stage==="view";
  el("confirm").hidden=state.stage!=="open";
  el("done").hidden=state.stage!=="done";
  el("pickA").setAttribute("aria-pressed",String(state.variant==="A"));
  el("pickB").setAttribute("aria-pressed",String(state.variant==="B"));
  el("trace").textContent=state.trace.join(" → ");
 };
 for(const variant of ["A","B"])
  el("pick"+variant).addEventListener("click",()=>{state=select(variant);draw();});
 el("cta").addEventListener("click",()=>{state=advance(state,"click");draw();el("confirm").focus();});
 el("confirm").addEventListener("click",()=>{state=advance(state,"confirm");draw();el("done").focus();});
 draw();
}
