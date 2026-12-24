"""Static style and behavior for the portable report. Data is inserted as text only."""
CSS = """
*{box-sizing:border-box}
:root{--ink:#102e43;--dim:#526a7c;--line:#dbe4e9;--mint:#0a7063;--red:#a13b15;--blue:#23568a;
background:#f1f5f7;color:var(--ink);font:15px/1.6 "Segoe UI","Microsoft YaHei",sans-serif;
font-variant-numeric:tabular-nums;scroll-padding-top:12px}
body,h1,h2,h3,p,ul,dl,dd{margin:0}
a{color:var(--blue);text-decoration:none}a:hover{text-decoration:underline}
button,input,select{font:inherit;color:inherit;background:white;border:1px solid #c5d3da;border-radius:6px;
padding:6px 12px;min-width:0}button,select,label,input[type=checkbox]{cursor:pointer}button:disabled{opacity:.4;cursor:default}
button:not(:disabled):hover{border-color:var(--mint);color:var(--mint)}:focus-visible{outline:3px solid #db9606;outline-offset:2px}
main,.top{width:min(1160px,94%);margin:auto}
header{background:#102e43;color:white}
.top,nav,.line,.pages div,.heading,.brand,.tools{display:flex;align-items:center;gap:16px}
.top{padding:14px 0}.brand{font:700 21px/1.25 "Segoe UI",sans-serif;gap:9px;letter-spacing:-.3px}
.brand span{background:repeating-linear-gradient(90deg,#54debc 0 5px,transparent 5px 9px);
width:23px;height:22px;transform:skew(-19deg);display:inline-block}
nav{margin-left:auto;gap:25px}nav a{color:#d3e4ed}#print{background:#20445b;color:white;border-color:#57798c;margin-left:12px}
h1{font-size:clamp(23px,3vw,31px)}h2{font-size:20px}h3{font-size:16px;margin:16px 0 7px;overflow-wrap:anywhere}
.line,.heading{justify-content:space-between;flex-wrap:wrap}.heading{margin:20px 0 14px}
.heading span,.shape{font-size:13px;padding:3px 10px;background:#f8ead1;border-radius:4px;color:#7c5018}
.shape{background:#e2f5f0;color:#176d62;margin-left:7px}
.summary,.duty,.notes,.values,#picks{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:24px}
section{margin-bottom:16px;border:1px solid var(--line);padding:22px 26px;background:white;border-radius:12px;min-width:0}
.summary{grid-template-columns:1.5fr 1fr;background:#10384a;color:white;border:none;align-items:center;gap:36px}
.summary.fail{background:#423641}.summary h2{font-size:25px;margin:4px 0 8px}
.eyebrow{color:#99eedc;font-weight:600}.fail .eyebrow{color:#ffd193}.why{border-left:1px solid #ffffff33;padding-left:28px}
.parts{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:8px 0 12px}
.parts dt,.summary small,.fine{color:#c5d8df}.parts dd{font-size:18px;overflow-wrap:anywhere}
.why p{font-weight:600}.why ul{list-style:none;padding:0;margin:6px 0}
.why button{background:transparent;color:white;padding:3px 0;border:0;display:grid;align-items:center;gap:8px;
width:100%;grid-template-columns:1.75fr 1fr 56px;text-align:left;font-size:14px}
.why button:hover{color:#ffe9ab}.why b{text-align:right}
meter{width:100%;height:14px}meter::-webkit-meter-bar{background:#ffffff26;border:0}
meter::-webkit-meter-optimum-value{background:#edb364;border-radius:4px}
dt,.muted,.fine,footer,#count{font-size:14px}.muted,dt,footer,#count,small{color:var(--dim)}
.muted{margin:6px 0}.muted b{color:var(--ink)}dd{font-weight:600}
.duty{gap:36px}.duty dl{display:grid;grid-template-columns:1fr 1fr;gap:0 22px;margin-top:6px}
.duty dl div{display:flex;justify-content:space-between;align-items:baseline;gap:5px;flex-wrap:wrap;
padding:8px 0;border-bottom:1px solid var(--line)}.duty small{font-weight:400}
.velocity{display:block;width:100%;max-height:174px;font-size:13px;fill:var(--dim);margin:6px 0}
.tools{margin:16px 0;gap:10px}.tools input{flex:1}
.scroll{overflow:auto;min-width:0}.scroll table{width:100%;border-collapse:collapse;font-size:14px}
th,td{padding:8px 10px;white-space:nowrap;text-align:right;border-bottom:1px solid var(--line)}
th{color:#466171;font-size:13px;background:#eff4f6;font-weight:600}tr:hover td{background:#f5fafb}
th:first-child,td:first-child,.catalog :is(th,td):nth-child(-n+5){text-align:left}
.scroll :is(th,td):first-child{position:sticky;left:0;background:#f4f8fa}
.good{color:var(--mint);font-weight:600}.bad{color:var(--red);font-weight:600}
td.bad{background:#fff3ed}.catalog button{padding:3px 10px;margin-left:4px;font-weight:700}
.catalog [aria-pressed=true]{background:var(--mint);color:white!important;border-color:transparent}
.catalog .b[aria-pressed=true]{background:var(--blue)}
.pages{margin-top:14px}.pages span{font-size:13px}
#picks{gap:12px;margin:16px 0 12px}#picks article{padding:12px 16px;border-radius:6px;
background:#ecf8f5;border-left:4px solid var(--mint);overflow-wrap:anywhere}
#picks article.b{background:#eef4fa;border-color:var(--blue)}#picks p{font-size:14px}
#matrix,#phases{margin-top:16px}#matrix td:nth-child(3),#matrix th:nth-child(3),
#matrix td:nth-child(6),#matrix th:nth-child(6){border-left:2px solid var(--line)}
.values>div{min-width:0}.notes{gap:0 30px}.notes p{margin-bottom:9px}
.caution{background:#fdf5e7;color:#674417;padding:13px 16px;border-radius:7px;margin-top:17px}
footer{text-align:center;padding:6px 0 24px}
@media(max-width:930px){
.summary,.duty,.values{grid-template-columns:1fr;gap:16px}.why{border-left:0;border-top:1px solid #ffffff33;
padding:13px 0 0}.tools{flex-wrap:wrap}.tools input{flex-basis:100%}.tools select{flex:1}
nav{gap:14px}.duty dl{column-gap:40px}}
@media(max-width:680px){
section{padding:16px}#picks,.notes{grid-template-columns:1fr}
.top{flex-wrap:wrap;gap:10px;justify-content:space-between}nav{order:3;width:100%;justify-content:space-between}
.heading{gap:4px;margin:13px 0}.heading span{font-size:12px}.parts{grid-template-columns:1fr 1fr;gap:8px}
.why button{grid-template-columns:1.8fr 1fr 46px;font-size:13px}.duty dl{column-gap:16px}
.duty dl div{flex-direction:column;gap:1px}.velocity{font-size:16px}.tools{gap:7px}
.tools select,.tools button{padding:7px 5px;font-size:13px}#reason{flex:1.6}
.pages,.pages div{gap:9px}.scroll table{font-size:13px}td,th{padding:7px}.line{gap:8px}
.summary h2{font-size:22px}.pages div{margin-left:auto}}
@media screen and (max-width:680px){
.catalog,.catalog tbody,#matrix table,#matrix tbody{display:block}
.catalog thead,#matrix thead{position:absolute;clip-path:inset(100%);width:1px;height:1px;overflow:hidden}
.catalog tr,#matrix tr{display:grid;gap:2px 5px;border-bottom:1px solid var(--line);padding:7px 0}
.catalog tr{grid-template-columns:repeat(4,minmax(0,1fr))}
#matrix tr{grid-template-columns:repeat(3,minmax(0,1fr))}
.catalog tr td,#matrix tr td{white-space:normal;overflow-wrap:anywhere;text-align:left;position:static;
padding:2px 1px;border:0!important;align-self:center}
.catalog td::before,#matrix td:nth-child(n+3)::before{content:attr(data-label);display:block;color:var(--dim);font-size:11px}
.catalog td:only-child,#matrix td:first-child{grid-column:1/-1}
.catalog td:first-child:not(:only-child){grid-row:1;grid-column:1;background:none;font-weight:600}
.catalog td:first-child::before{display:inline;content:"＃"}
.catalog td:nth-child(8){grid-row:1;grid-column:2/5}
.catalog td:nth-child(9){grid-column:3/5;text-align:right}
.catalog td:nth-child(n+8)::before,.catalog td:only-child::before{content:none}
.catalog button{padding:5px 13px}#matrix tr td:first-child{grid-column:1/3;font-weight:600}
#matrix td:nth-child(2){text-align:right}#matrix tr td:first-child{background:none}
#phases::before{content:"左右滑动表格，查看各阶段的载荷与转矩";font-size:12px;color:var(--dim)}
.values table td,.values table th{white-space:normal;overflow-wrap:anywhere}
}
@page{size:A4;margin:12mm}
@media print{
:root{background:white;font-size:10pt;print-color-adjust:exact;-webkit-print-color-adjust:exact}
header,#browse,#checks label,footer{display:none}main{width:100%}section{padding:6px 0;border:0;margin-bottom:8px}
.heading{margin-top:0}.summary{padding:14px;gap:14px;grid-template-columns:1.2fr 1fr}
.parts{grid-template-columns:repeat(2,1fr);gap:4px}.why{border:0;padding:0}
.duty,.notes,#picks{grid-template-columns:1fr 1fr;gap:12px}.duty dl{gap:0 10px}
.duty dl div{padding:4px 0;display:block}#picks p,.muted,.fine,dt{font-size:9pt}
.values{grid-template-columns:1fr 1fr;gap:12px}.scroll{overflow:visible}.scroll table,.scroll th{font-size:8.8pt}
.scroll td,.scroll th{white-space:normal;padding:4px;position:static!important;overflow-wrap:anywhere}
tr,.notes div,.duty,.summary,#picks,.caution{break-inside:avoid}h2,h3{break-after:avoid}
#checks,#spectrum,#values,#basis{break-before:page}.values h3{margin:4px 0 2px}
.values .scroll td,.values .scroll th{padding:2px 3px}
}
"""

SCRIPT = r"""
"use strict";
const $ = id => document.getElementById(id);
const data = JSON.parse($("dataset").textContent);
const rows = data.result.combinations, motion = data.result.motion, parts = Object.keys(data.parts);
const keys = rows.map(r => parts.map(k => r.ids[k]).join(" ").toLowerCase());
const picks = rows.length > 1 ? [0,1] : [0], letters = ["A","B"];
const fmt = x => Number(x.toPrecision(6)).toString();
const name = (r,i) => letters[i]+"  ·  #"+(picks[i]+1)+"  "+parts.map(k=>r.ids[k]).join(" / ");
const reasons = row => row.reasons.map(r=>data.checks[r]).join("、");
function node(tag,text,cls){
    const el=document.createElement(tag);
    if(text!==undefined) el.textContent=text;
    if(cls) el.className=cls;
    return el;
}
function table(target,headers){
    const root=node("table"), head=root.createTHead().insertRow();
    for(const title of headers) head.append(node("th",title));
    target.append(root);
    return root.createTBody();
}
function line(body,values){
    const tr=body.insertRow();
    values.forEach((val,i)=>{
        const cell=val instanceof Node ? val : node("td",val);
        cell.dataset.label=body.parentNode.tHead.rows[0].cells[i].textContent;
        tr.append(cell);
    });
    return tr;
}
function choose(i,index){
    const old=picks[i], other=picks.indexOf(index);
    if(other>=0) picks[other]=old;
    picks[i]=index;
    display();
    compare();
}
let page=0, matches=[], size=8;
function filter(){
    const words=$("query").value.trim().toLowerCase().split(/\s+/), status=$("status").value;
    const reason=$("reason").value;
    matches=rows.map((_,i)=>i).filter(i=>
        (!status || rows[i].feasible===(status==="yes")) &&
        (!reason || rows[i].reasons.includes(reason)) && words.every(word=>keys[i].includes(word)));
    page=0;
    display();
}
function display(){
    const body=$("rows"), pages=Math.ceil(matches.length/size);
    body.replaceChildren();
    $("count").textContent="匹配 "+matches.length+" / "+rows.length+" 组";
    $("page").textContent=(pages?page+1:0)+" / "+pages;
    $("prev").disabled=page===0;
    $("next").disabled=page+1>=pages;
    if(!pages){
        const cell=body.insertRow().insertCell();
        cell.colSpan=9;
        cell.textContent="没有匹配项。请调整关键词或重置筛选。";
    }
    for(const index of matches.slice(page*size,page*size+size)){
        const r=rows[index], controls=node("td");
        picks.forEach((selected,i)=>{
            const b=node("button",letters[i],i?"b":"a");
            b.setAttribute("aria-label","将组合 "+(index+1)+" 选为 "+letters[i]);
            b.setAttribute("aria-pressed",selected===index);
            b.onclick=()=>choose(i,index);
            controls.append(b);
        });
        const status=node("td",r.feasible?"可行":"淘汰 · "+r.reasons.length,r.feasible?"good":"bad");
        status.title=reasons(r);
        line(body,[index+1,...parts.map(k=>r.ids[k]),r.cost_points,fmt(r.worst_utilization*100)+"%",status,controls]);
    }
}
function matrix(selected){
    const root=$("matrix");
    root.replaceChildren();
    const headers=["校核项","单位"];
    selected.forEach((r,i)=>headers.push(letters[i]+" 实算",letters[i]+" 判据",letters[i]+" 裕量"));
    const body=table(root,headers), ops={"<=":"≤",">=":"≥","=":"="};
    selected[0].checks.forEach((c,j)=>{
        const pair=selected.map(r=>r.checks[j]);
        if($("failOnly").checked && pair.every(t=>t.pass)) return;
        const row=[data.checks[c.key],c.unit==="1"?"—":c.unit];
        for(const t of pair){
            let a=fmt(t.actual), b=fmt(t.limit);
            if(a===b && t.actual!==t.limit){a=String(t.actual);b=String(t.limit)}
            const margin=t.margin_pct===null ? (t.pass?"匹配":"不匹配") : fmt(t.margin_pct)+"%";
            row.push(a,ops[t.op]+" "+b,node("td",margin,t.pass?"good":"bad"));
        }
        line(body,row);
    });
    if(!body.rows.length) root.replaceChildren(node("p","当前对比组合均通过全部校核。","good"));
}
function spectrum(selected){
    const root=$("phases");
    root.replaceChildren();
    const common=table(root,["阶段","时长 s","起速 mm/s","末速 mm/s","加速度 mm/s²","行程 mm","轴向力 N"]);
    for(const p of motion.phases) line(common,[data.phases[p.name],
        ...[p.duration_s,p.start_mm_s,p.end_mm_s,p.accel_mm_s2,p.distance_mm,p.force_n].map(fmt)]);
    selected.forEach((r,i)=>{
        root.append(node("h3",name(r,i)));
        const body=table(root,["阶段","丝杠转数","轴向折算 N·m","输出 N·m","电机 N·m","轴承动载 N"]);
        for(const p of r.spectrum) line(body,[data.phases[p.name],
            ...[p.turns,p.screw_nm,p.output_nm,p.motor_nm,p.bearing_n].map(fmt)]);
    });
}
function compare(){
    const selected=picks.map(index=>rows[index]);
    for(const id of ["picks","metrics","parameters"]) $(id).replaceChildren();
    selected.forEach((r,i)=>{
        const card=node("article",undefined,i?"b":"a");
        card.append(node("b",name(r,i)),node("p",(r.feasible?"可行":"淘汰")+"　成本分 "+r.cost_points+
            "　最高利用率 "+fmt(100*r.worst_utilization)+"%",r.feasible?"good":"bad"));
        if(!r.feasible) card.append(node("p","未通过 "+reasons(r)));
        $("picks").append(card);
    });
    matrix(selected);
    spectrum(selected);
    $("metrics").append(node("h3","传动与寿命"));
    const body=table($("metrics"),["计算量",...letters.slice(0,selected.length)]);
    for(const [key,title] of Object.entries(data.metrics)) line(body,[title,...selected.map(r=>fmt(r.metrics[key]))]);
    for(const part of parts){
        const items=selected.map(r=>data.request[part+"s"].find(rec=>rec.id===r.ids[part]));
        $("parameters").append(node("h3",data.parts[part]));
        const params=table($("parameters"),["目录参数",...items.map((item,i)=>letters[i]+" · "+item.id)]);
        for(const key of Object.keys(items[0])) if(key!=="id")
            line(params,[data.fields[key]||key,...items.map(item=>String(item[key]))]);
    }
}
function reset(){
    for(const id of ["query","status","reason"]) $(id).value="";
    filter();
}
for(const id of ["query","status","reason"]) $(id).oninput=filter;
$("reset").onclick=reset;
$("prev").onclick=()=>{page--;display()};
$("next").onclick=()=>{page++;display()};
$("failOnly").onchange=()=>matrix(picks.map(i=>rows[i]));
$("print").onclick=()=>window.print();
for(const btn of document.querySelectorAll("[data-reason]")) btn.onclick=()=>{
    reset();
    $("reason").value=btn.dataset.reason;
    filter();
    $("browse").scrollIntoView();
};
window.addEventListener("beforeprint",()=>{
    const previous=$("failOnly").checked;
    $("failOnly").checked=false;
    matrix(picks.map(i=>rows[i]));
    $("failOnly").checked=previous;
});
window.addEventListener("afterprint",()=>matrix(picks.map(i=>rows[i])));
filter();
compare();
"""
