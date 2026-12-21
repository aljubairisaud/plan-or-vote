"""Build SCREEN-TOOL.html (one offline file) from HUMAN_CHECK_sheet.csv + ../screening/CRITERIA.txt.
Same idea as the NLP annotation tool: open in any browser, type name, one key per paper, Export -> CSV that
`python human_check.py score <exported.csv>` reads directly. No AI label is embedded.  Build: python build_screen_tool.py"""
import csv, html, json
from pathlib import Path

HERE = Path(__file__).resolve().parent
import sys as _s
R2 = _s.argv[1:] == ["round2"]  # round 2: fresh 40-record blind sample in round2/
SRC = HERE / "round2" if R2 else HERE
rows = list(csv.DictReader(open(SRC / "HUMAN_CHECK_sheet.csv", encoding="utf-8-sig")))
items = [{"n": r["n"], "rid": r["rid"], "t": r["title"], "a": r["abstract"]} for r in rows]
import sys
RECHECK = sys.argv[1:] == ["recheck"]  # adjudication round: only the human-vs-AI disagreements, both first answers shown
OUT, SKEY, DL = "SCREEN-TOOL.html", "screenchk", "HUMAN_CHECK_"
if RECHECK:
    key = {r["rid"]: r["ai_to_fulltext"] == "1" for r in csv.DictReader(open(HERE / "_key_do_not_open.csv", encoding="utf-8"))}
    first = {r["rid"]: r for r in csv.DictReader(open(HERE / "HUMAN_CHECK_Saud.csv", encoding="utf-8-sig"))}
    dec = lambda r: r["decision (include/exclude/unsure)"]
    items = [dict(it, p=f"First round - you: {dec(first[it['rid']])} ({first[it['rid']]['code (I or E1-E5)']}) | AI: {'forward' if key[it['rid']] else 'exclude'}. Re-read the criteria and decide again.")
             for it in items if (dec(first[it["rid"]]) != "exclude") != key[it["rid"]]]
    OUT, SKEY, DL = "RECHECK-TOOL.html", "recheck", "HUMAN_RECHECK_"
if R2:
    OUT, SKEY, DL = "round2/SCREEN-TOOL-round2.html", "screenchk2", "HUMAN_CHECK2_"
    _R = {json.loads(l)["rid"]: json.loads(l) for l in open(HERE.parent / "records.jsonl", encoding="utf-8")}
    items = [dict(it, y=_R[it["rid"]].get("year", ""), src=_R[it["rid"]].get("source", ""), v=(_R[it["rid"]].get("venue") or "")[:90]) for it in items]
crit = (HERE.parent / "screening" / "CRITERIA.txt").read_text(encoding="utf-8").split("OUTPUT:")[0]

TPL = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Screening check</title>
<style>
:root{--bg:#f6f5f2;--card:#fff;--ink:#1f2328;--mute:#6b7075;--line:#dedbd4;--acc:#1f6f5c;--onacc:#fff;--ex:#a0381b;--sel:#e6f2ee;--hl:#fff1b8}
@media (prefers-color-scheme:dark){:root{--bg:#16181b;--card:#1f2226;--ink:#e6e6e3;--mute:#9aa0a6;--line:#33373c;--acc:#5fbfa3;--onacc:#0f1a17;--ex:#e08a6a;--sel:#1d3530;--hl:#4a4320}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 "Segoe UI",Tahoma,"Noto Naskh Arabic",sans-serif}
header{position:sticky;top:0;z-index:5;background:var(--card);border-bottom:1px solid var(--line);padding:10px 16px;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
header h1{font-size:17px;margin:0}
.bar{flex:1 1 200px;height:10px;background:var(--line);border-radius:6px;overflow:hidden;min-width:120px}
.bar>i{display:block;height:100%;background:var(--acc);width:0;transition:width .2s}
button,input{font:inherit;color:inherit}
button{border:1px solid var(--line);background:var(--card);border-radius:10px;padding:8px 12px;cursor:pointer}
button:hover{border-color:var(--acc)}
.primary{background:var(--acc);color:var(--onacc);border-color:var(--acc)}
main{max-width:1200px;margin:0 auto;padding:16px;display:grid;grid-template-columns:1fr 380px;gap:16px}
@media (max-width:950px){main{grid-template-columns:1fr}}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px}
#prog{color:var(--mute);font-size:14px}
#title{font-size:21px;line-height:1.4;margin:6px 0 10px}
#abs{font-size:16px;line-height:1.7;max-height:52vh;overflow:auto;border-bottom:1px solid var(--line);padding-bottom:10px}
mark{background:var(--hl);color:inherit;border-radius:3px;padding:0 2px}
.opts{display:grid;grid-template-columns:repeat(7,1fr);gap:8px;margin-top:12px}
@media (max-width:640px){.opts{grid-template-columns:repeat(4,1fr)}}
.opt{border:2px solid var(--line);border-radius:12px;padding:8px 4px;text-align:center;cursor:pointer;user-select:none;font-weight:700;line-height:1.25}
.opt small{display:block;color:var(--mute);font-weight:400;font-size:11.5px}
.opt kbd{font:11px monospace;color:var(--mute);border:1px solid var(--line);border-radius:4px;padding:0 4px}
.opt.in{color:var(--acc)}.opt.ex{color:var(--ex)}
.opt.on{border-color:currentColor;background:var(--sel)}
#note{width:100%;margin-top:10px;border:1px solid var(--line);border-radius:8px;padding:6px 10px;background:var(--bg)}
.nav{display:flex;justify-content:space-between;margin-top:12px;align-items:center;gap:8px;flex-wrap:wrap;color:var(--mute);font-size:13px}
.grid{display:flex;flex-wrap:wrap;gap:3px;margin-top:14px}
.grid a{width:14px;height:14px;border-radius:3px;background:var(--line);display:block;cursor:pointer}
.grid a.i{background:var(--acc)}.grid a.e{background:var(--ex)}.grid a.cur{outline:2px solid var(--ink)}
#toast{position:fixed;bottom:18px;left:50%;transform:translateX(-50%);background:var(--ink);color:var(--bg);padding:8px 16px;border-radius:10px;opacity:0;transition:opacity .2s;pointer-events:none}
#toast.show{opacity:.92}
#welcome,#finish{text-align:center;padding:20px 0}
#welcome input{font-size:18px;padding:8px 12px;border:1px solid var(--line);border-radius:10px;background:var(--bg);width:min(320px,90%)}
.ar{direction:rtl;color:var(--mute)}
pre{white-space:pre-wrap;font:13px/1.5 "Segoe UI",Tahoma,sans-serif;margin:0}
#finish{display:none}
</style></head><body>
<header><h1>Screening check · فحص الفرز</h1><span>👤 <b id="whoShow"></b></span>
<div class="bar"><i id="barfill"></i></div>
<button id="exp" class="primary">⬇ Export CSV</button></header>
<main>
<div class="card">
<div id="welcome">
 <h2>Welcome · أهلاً 👋</h2>
 <p>Type your name and start. Answers save in this browser; stop and continue any time.</p>
 <p class="ar">اكتب اسمك وابدأ. الإجابات تُحفظ تلقائياً في المتصفح، وتقدر تكمل لاحقاً.</p>
 <p><input id="who" placeholder="name / الاسم" autocomplete="off"></p>
 <p><button id="start" class="primary">Start · ابدأ</button></p>
 <p style="color:var(--mute);font-size:14px">Read the criteria on the right first (1 min) · اقرأ المعايير أولاً</p>
</div>
<div id="work" style="display:none">
 <div id="prog"></div>
 <div id="prior" style="color:var(--ex);font-weight:600;margin-top:6px"></div>
 <div id="title"></div>
 <div id="abs"></div>
 <div class="opts" id="opts"></div>
 <input id="note" placeholder="note (optional) · ملاحظة (اختياري)">
 <div class="nav"><button id="prev">← Back</button>
  <span>Keys: <b>I</b> include · <b>U</b> unsure · <b>1–5</b> exclude E1–E5 · auto-next · ← → move</span>
  <button id="next" class="primary">Next →</button></div>
 <div class="grid" id="grid"></div>
</div>
<div id="finish"><h2>🎉 Done! خلصت</h2><p>Click <b>Export</b> and send the file · اضغط تصدير وأرسل الملف</p>
<button class="primary" onclick="document.getElementById('exp').click()">⬇ Export CSV</button>
<p><button id="review">Review answers · مراجعة</button></p></div>
</div>
<aside class="card"><b>Criteria (same rules the AI used)</b><pre>__CRIT__</pre></aside>
</main>
<div id="toast"></div>
<script>
const ITEMS=__ITEMS__;
const OPT=[["include","I","Include","i","in"],["unsure","I","Unsure","u","in"],["exclude","E1","E1 survey","1","ex"],["exclude","E2","E2 robot / non-LLM","2","ex"],
 ["exclude","E3","E3 training only","3","ex"],["exclude","E4","E4 no comparison","4","ex"],["exclude","E5","E5 not planning","5","ex"]];
const HL=/\b(LLMs?|large language models?|agents?|plan(?:s|ning|ner|ners)?|ReAct|replan\w*|hierarch\w*|decompos\w*|self-consistency|voting|sampl\w*|compute|budget|robot\w*|embodied|motion|path planning|survey|review|fine-tun\w*|reinforcement)\b/gi;
let started=false,who="",pos=0,reviewing=false;
const $=s=>document.querySelector(s);
const key=()=>"__SKEY__|"+who.trim().toLowerCase();
function load(){try{return JSON.parse(localStorage.getItem(key())||"{}")}catch(e){return {}}}
function store(d){try{localStorage.setItem(key(),JSON.stringify(d))}catch(e){toast("⚠ cannot save in browser - export now")}}
function toast(m){const t=$("#toast");t.textContent=m;t.classList.add("show");clearTimeout(t._h);t._h=setTimeout(()=>t.classList.remove("show"),1500)}
const esc=s=>s.replace(/[&<>]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;"}[c]));
const hl=s=>esc(s).replace(HL,"<mark>$&</mark>");
$("#opts").innerHTML=OPT.map(([d,c,l,k,cls],i)=>`<div class="opt ${cls}" data-i="${i}">${l.split(" ")[0]}<small>${l.split(" ").slice(1).join(" ")||"&nbsp;"} <kbd>${k.toUpperCase()}</kbd></small></div>`).join("");
function show(){
 const d=load(),n=ITEMS.filter(x=>d[x.rid]).length;
 $("#barfill").style.width=(100*n/ITEMS.length)+"%";
 if(n===ITEMS.length&&!reviewing){$("#work").style.display="none";$("#finish").style.display="block";return}
 $("#work").style.display="";$("#finish").style.display="none";
 pos=Math.max(0,Math.min(pos,ITEMS.length-1));const it=ITEMS[pos],r=d[it.rid];
 $("#prior").textContent=it.p||"";$("#title").innerHTML=hl(it.t);$("#abs").innerHTML=hl(it.a||"(no abstract)");$("#abs").scrollTop=0;
 $("#note").value=r?r.note||"":"";
 document.querySelectorAll(".opt").forEach(e=>e.classList.toggle("on",!!r&&+e.dataset.i===r.i));
 $("#prog").textContent=`Paper ${pos+1} / ${ITEMS.length} · done ${n} / ${ITEMS.length} · ${it.rid}`;
 $("#grid").innerHTML=ITEMS.map((x,i)=>`<a class="${d[x.rid]?(d[x.rid].i<2?'i':'e'):''}${i===pos?' cur':''}" title="${i+1}" data-i="${i}"></a>`).join("");
}
function nextOpen(){const d=load(),i=ITEMS.findIndex(x=>!d[x.rid]);pos=i<0?ITEMS.length-1:i}
function pick(i){const d=load(),it=ITEMS[pos];d[it.rid]={i,note:$("#note").value.trim(),t:new Date().toISOString()};store(d);
 document.querySelectorAll(".opt").forEach(e=>e.classList.toggle("on",+e.dataset.i===i));
 setTimeout(()=>{reviewing?pos++:nextOpen();show()},200)}
function saveNote(){const d=load(),it=ITEMS[pos];if(d[it.rid]){d[it.rid].note=$("#note").value.trim();store(d)}}
document.querySelectorAll(".opt").forEach(e=>e.onclick=()=>pick(+e.dataset.i));
$("#grid").onclick=e=>{if(e.target.dataset.i){saveNote();reviewing=true;pos=+e.target.dataset.i;show()}};
$("#next").onclick=()=>{saveNote();pos++;show()};
$("#prev").onclick=()=>{saveNote();reviewing=true;pos--;show()};
$("#review").onclick=()=>{reviewing=true;pos=0;show()};
$("#note").onchange=saveNote;
function begin(){who=$("#who").value.trim();if(!who){$("#who").focus();toast("type your name");return}
 try{localStorage.setItem("__SKEY__|who",who)}catch(e){}
 $("#whoShow").textContent=who;$("#welcome").style.display="none";started=true;nextOpen();show()}
$("#start").onclick=begin;$("#who").onkeydown=e=>{if(e.key==="Enter")begin()};
document.addEventListener("keydown",e=>{if(e.target.tagName==="INPUT"||!started)return;const k=e.key.toLowerCase();
 const i=OPT.findIndex(o=>o[3]===k);if(i>=0)return pick(i);
 if(e.key==="ArrowLeft")$("#prev").click();if(e.key==="ArrowRight")$("#next").click()});
const q=s=>'"'+String(s).replace(/"/g,'""')+'"';
$("#exp").onclick=()=>{if(!who){toast("type your name first");return}
 const d=load();let n=0,csv="﻿n,rid,title,abstract,decision (include/exclude/unsure),code (I or E1-E5),note,annotator,time\n";
 ITEMS.forEach(x=>{const r=d[x.rid];if(r)n++;const o=r?OPT[r.i]:null;
  csv+=[x.n,x.rid,q(x.t),q(x.a),o?o[0]:"",o?o[1]:"",q(r?r.note:""),q(who),r?r.t:""].join(",")+"\n"});
 if(n<ITEMS.length&&!confirm(`${n}/${ITEMS.length} answered. Export anyway?`))return;
 const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([csv],{type:"text/csv"}));
 a.download=`__DL__${who.replace(/\W+/g,"_")||"rater"}.csv`;a.click();toast(`✔ ${n} rows exported`)};
try{who=localStorage.getItem("__SKEY__|who")||""}catch(e){}
$("#who").value=who;
</script></body></html>"""

# Round 2: same disk-saving layer as the full-text review tool (served by ../fulltext_26/review_server.py on 127.0.0.1:8628).
DISK = {
 """function load(){try{return JSON.parse(localStorage.getItem(key())||"{}")}catch(e){return {}}}""":
 """const SRV=location.protocol.startsWith("http");let MEM={};const BUILD="__BUILD__";
const nAns=d=>ITEMS.filter(x=>d[x.rid]&&d[x.rid].i!==undefined).length;
function load(){if(SRV)return JSON.parse(JSON.stringify(MEM));try{return JSON.parse(localStorage.getItem(key())||"{}")}catch(e){return {}}}""",
 """function store(d){try{localStorage.setItem(key(),JSON.stringify(d))}catch(e){toast("⚠ cannot save in browser - export now")}}""":
 """function store(d){MEM=d;try{localStorage.setItem(key(),JSON.stringify(d))}catch(e){}
 if(SRV){fetch("/save",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({who,data:d})})
  .then(r=>r.json()).then(j=>{$("#saved").textContent="✔ saved to disk "+nAns(d)+"/"+ITEMS.length;$("#saved").style.color="";
   if(j.build&&j.build!==BUILD&&!document.getElementById("stale"))document.body.insertAdjacentHTML("afterbegin",'<div id="stale" style="background:#8a5a00;color:#fff;padding:8px 16px;text-align:center;font-weight:600">A newer version exists - press F5 (answers are safe on disk)</div>')})
  .catch(()=>{$("#saved").textContent="⚠ NOT saved - server stopped, press Export";$("#saved").style.color="var(--ex)"})}
 else $("#saved").textContent="✔ saved in browser "+nAns(d)+"/"+ITEMS.length}""",
 """function begin(){who=$("#who").value.trim();if(!who){$("#who").focus();toast("type your name");return}""":
 """async function begin(){who=$("#who").value.trim();if(!who){$("#who").focus();toast("type your name");return}
 if(SRV){try{MEM=await (await fetch("/load?who="+encodeURIComponent(who))).json()}catch(e){MEM={}}
  let ls={};try{ls=JSON.parse(localStorage.getItem(key())||"{}")}catch(e){}
  for(const k in ls)if(!MEM[k])MEM[k]=ls[k];$("#saved").textContent="✔ saved to disk "+nAns(MEM)+"/"+ITEMS.length}""",
 """<button id="exp" class="primary">⬇ Export CSV</button></header>""":
 """<span id="saved" style="color:var(--mute);font-size:13px"></span>
<button id="exp" class="primary">⬇ Export CSV</button></header>""",
 """$("#note").onchange=saveNote;""":
 """$("#note").onchange=saveNote;
let _nt;$("#note").addEventListener("input",()=>{clearTimeout(_nt);const rid=ITEMS[pos].rid,v=$("#note").value.trim();
 _nt=setTimeout(()=>{const d=load();if(d[rid]&&(d[rid].note||"")!==v){d[rid].note=v;store(d)}},400)});""",
 """try{who=localStorage.getItem("__SKEY__|who")||""}catch(e){}
$("#who").value=who;""":
 """if(location.protocol==="data:"||location.origin==="null"||location.protocol==="file:")document.body.insertAdjacentHTML("afterbegin",'<div style="background:#a0381b;color:#fff;padding:10px 16px;font-weight:600;text-align:center">Open this tool at http://localhost:8628 so every answer is saved to disk · افتح الأداة من الرابط</div>');
try{who=localStorage.getItem("__SKEY__|who")||""}catch(e){}
$("#who").value=who;
if(who){begin().then(()=>toast("Welcome back "+who+" - progress restored · تم استرجاع التقدم"))}""",
}
CHECK = {
 """ <div id="abs"></div>""":
 """ <div id="meta" style="color:var(--mute);font-size:13.5px;margin:-4px 0 8px"></div>
 <div id="abs"></div>
 <div id="ck" style="margin-top:10px;border:1px solid var(--line);border-radius:10px;padding:8px 12px;font-size:14.5px"></div>""",
 """function show(){""":
 """const CKQ=[["I1","Is an LLM the agent or the planner?","E2"],["I2","Are measured results reported (not a survey/position)?","E1"],
 ["I3","Are 2+ planning strategies compared (or compute/sampling/reliability/length vs planning)?","E4"],
 ["I4","Multi-step task in language / web / tool / travel / calendar / software / game / text setting?","E5"]];
const ckGet=rid=>((load()._ck||{})[rid])||{};
function ckSet(rid,q,v){const d=load();d._ck=d._ck||{};d._ck[rid]=Object.assign({},d._ck[rid],{[q]:v});store(d);drawCk()}
function drawCk(){const it=ITEMS[pos],c=ckGet(it.rid);
 const btn=(q,v,l)=>`<button data-q="${q}" data-v="${v}" style="padding:2px 9px;margin-left:4px;${c[q]===v?'background:var(--sel);border-color:var(--acc);font-weight:700':''}">${l}</button>`;
 let h='<b>Quick check (optional) · فحص سريع</b>'+CKQ.map(([q,t])=>`<div style="display:flex;justify-content:space-between;gap:8px;margin-top:4px"><span>${q} ${t}</span><span style="white-space:nowrap">${btn(q,"y","Yes")}${btn(q,"n","No")}${btn(q,"u","?")}</span></div>`).join("");
 const no=CKQ.find(([q])=>c[q]==="n"),all=CKQ.every(([q])=>c[q]==="y"),unk=CKQ.some(([q])=>c[q]==="u");
 h+=`<div style="margin-top:6px;font-weight:600;color:${no?'var(--ex)':'var(--acc)'}">${no?`Suggests: exclude — ${no[0]} = No → ${no[0]==="I4"?"E5 (or E2 if robot/embodied)":no[2]}`:all?"Suggests: include (I)":unk?"Suggests: unsure (U) only if the abstract really does not tell":""}</div>`;
 $("#ck").innerHTML=h;$("#ck").querySelectorAll("button").forEach(b=>b.onclick=()=>ckSet(it.rid,b.dataset.q,b.dataset.v))}
function show(){""",
 """$("#prior").textContent=it.p||"";""":
 """$("#prior").textContent=it.p||"";$("#meta").textContent=[it.y,it.src,it.v].filter(Boolean).join(" · ");setTimeout(drawCk,0);""",
 """const d=load(),n=ITEMS.filter(x=>d[x.rid]).length;""":
 """const d=load(),n=ITEMS.filter(x=>d[x.rid]&&d[x.rid].i!==undefined).length;""",
}
if R2:
    for a, b in CHECK.items():
        assert TPL.count(a) == 1, a[:60]
        TPL = TPL.replace(a, b)
    import time
    for a, b in DISK.items():
        assert TPL.count(a) == 1, a[:60]
        TPL = TPL.replace(a, b)
    TPL = TPL.replace("__BUILD__", time.strftime("%Y%m%d-%H%M%S"))
out = TPL.replace("__SKEY__", SKEY).replace("__DL__", DL).replace("__CRIT__", html.escape(crit.strip())).replace("__ITEMS__", json.dumps(items, ensure_ascii=False).replace("</", "<\\/"))
(HERE / OUT).write_text(out, encoding="utf-8")
print("wrote", OUT, len(items), "papers")
