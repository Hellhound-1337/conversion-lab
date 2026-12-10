const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const {copy,select,advance}=require("../preview.js");
assert.notEqual(copy.A.headline,copy.B.headline);
assert.throws(()=>select("Z"),/unknown/i);
let s=select("A");
assert.equal(advance(s,"confirm"),s);
s=advance(s,"click");
assert.deepEqual(s.trace,["preview","cta_click"]);
s=advance(s,"confirm");
assert.equal(s.stage,"done");
assert.equal(advance(s,"confirm"),s);
assert.deepEqual(select("B").trace,["preview"]);
const path=process.argv[2] ?? "evidence/index.html";
const html=fs.readFileSync(path,"utf-8");
const code=html.match(/<script>([\s\S]*?)<\/script>/)[1];
assert.equal(code,fs.readFileSync("preview.js","utf-8"));
const dom=new Map();
let focused=null;
for(const id of ["headline","lead","cta","sample","confirm","done","pickA","pickB","trace"]){
 assert.ok(html.includes(`id="${id}"`));
 dom.set(id,{attributes:{},listeners:{},focus(){focused=id;},setAttribute(n,v){this.attributes[n]=v;},
  addEventListener(n,f){this.listeners[n]=f;}});
}
vm.runInNewContext(code,{document:{getElementById:id=>dom.get(id)}});
function get(id){return dom.get(id);}
function click(id){get(id).listeners.click();}
assert.equal(get("headline").textContent,copy.A.headline);
click("pickB");
assert.equal(get("headline").textContent,copy.B.headline);
assert.equal(get("pickB").attributes["aria-pressed"],"true");
click("cta");
assert.equal(focused,"confirm");assert.equal(get("sample").hidden,false);
click("confirm");
assert.equal(focused,"done");assert.match(get("trace").textContent,/mock_confirmation/);
click("pickA");
assert.equal(get("sample").hidden,true);
assert.equal(get("trace").textContent,"preview");
assert.equal(get("pickA").attributes["aria-pressed"],"true");
assert.ok(!/https?:|fetch\(|localStorage|XMLHttpRequest|sendBeacon|document\.cookie/.test(code));
console.log("Preview pure transitions and packaged DOM handlers passed in Node mock DOM");
