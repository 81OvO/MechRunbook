"""Render a solved discrete beam study with no network, host or browser dependencies."""
from base64 import b64encode
from hashlib import sha256
from html import escape
from json import dumps


_STYLE = """
*{box-sizing:border-box}
:root{--ink:#142f3d;--sub:#48626c;--line:#d7e2e4;--teal:#006c68;--rust:#a9411b;--paper:#f4f7f6}
body{background:var(--paper);margin:0;font:15px/1.5 system-ui,"Microsoft YaHei",sans-serif;color:var(--ink);font-variant-numeric:tabular-nums}
button,select,input{font:inherit;color:inherit;background:white;border:1px solid #b9cdce;border-radius:6px;padding:7px 12px;max-width:100%;min-width:0}
button,select{cursor:pointer}button:hover:not(:disabled),button:focus-visible{background:#e2f5f1}
button:disabled{opacity:.45;cursor:default}button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid #bd5700;outline-offset:2px}
main,.bar{width:min(1200px,94%);margin:auto}header{background:#102e3b;color:white}
.bar,.line,.tools,.legend,.stats,.pager{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.bar,.line,.pager{justify-content:space-between}.bar{padding:14px 0}.brand{font-weight:750;letter-spacing:.02em}
.brand::before{content:"";display:inline-block;width:12px;height:12px;margin-right:10px;box-shadow:inset 0 0 0 3px #75dcc5;transform:rotate(45deg)}
.bar button{background:transparent;color:white;border-color:#61828b;font-size:14px}.bar button:hover:not(:disabled){background:#205361}
h1,h2,h3,p,dl,dd,figure{margin:0}h1{font-size:clamp(24px,3vw,34px);line-height:1.3;letter-spacing:-.02em}
h2{font-size:19px}h3{font-size:16px;margin-bottom:9px}
main{padding-top:24px}section{margin:16px 0}small,.note,dt,.legend{color:var(--sub);font-size:13px}
.note{margin-top:7px;line-height:1.65;overflow-wrap:anywhere}
.mode{font-weight:650;color:var(--teal);border-bottom:3px solid #6ab6ab;padding:4px 0}
.summary{border-radius:12px;overflow:hidden;border:1px solid #11555a;background:#123d48;color:white;display:grid;grid-template-columns:1.1fr 2fr;gap:14px;padding:22px 24px}
.summary.none{background:#66321f;border-color:#66321f}
.summary h2{font-size:clamp(24px,2.4vw,31px);line-height:1.3;margin:5px 0}
.summary small,.summary dt{color:#d5f7eb}.summary.none small,.summary.none dt{color:#ffeadc}
.summary .stats{justify-content:space-evenly;gap:14px}.summary dd{font-size:clamp(21px,2.3vw,29px);font-weight:680}
.summary p{font-size:14px;color:#e8fbfe;grid-column:1/-1;border-top:1px solid #ffffff49;padding-top:12px}
.summary dd small{font-weight:400}.summary .stat{min-width:86px}
.grid{display:grid;grid-template-columns:1.05fr 1fr;gap:16px;align-items:start}
.panel{background:white;border:1px solid var(--line);border-radius:12px;padding:18px 20px;min-width:0}
.note strong{color:var(--ink)}.legend{gap:8px 16px;margin:10px 0 4px}
.legend > span::before{content:"";display:inline-block;width:9px;height:9px;margin-right:6px;border-radius:50%;background:#819aa5}
.legend .hot::before{background:#007d70}.legend .out::before{background:#d7dedd;border:1px solid #8ca2a7}
.legend .pick::before{background:#e16720;border-radius:1px;transform:rotate(45deg)}
svg{width:100%;height:auto;display:block;overflow:visible}svg text{font-family:inherit}
#plot{margin-top:6px;touch-action:pan-y}#plot circle[data-i]{cursor:pointer}
#plot circle[data-i]:hover{stroke:#bc4800;stroke-width:3}
#shape{max-width:192px}.section{display:grid;grid-template-columns:minmax(115px,38%) 1fr;align-items:center;gap:12px;margin:8px 0}
.section p,.description{overflow-wrap:anywhere}.section b{font-size:17px}
.badge{display:inline-block;font-size:12px;font-weight:650;background:#e2f5f1;color:#005a55;border-radius:5px;padding:3px 8px}
.badge.bad{color:#8d3415;background:#fff0e6}.bad{color:var(--rust)}.good{color:var(--teal)}
.scroll{overflow:auto;max-width:100%}table{width:100%;border-collapse:collapse;font-size:14px;white-space:nowrap}
td,th{text-align:right;padding:8px 10px;border-bottom:1px solid #e1e9e8}th{background:#eef4f3;color:#44646a;font-weight:600;font-size:13px}
td:first-child,th:first-child,td:last-child,th:last-child{text-align:left}
#checks td,#checks th{padding:6px 7px;font-size:13px}
#checks td:last-child,#checks th:last-child{text-align:right}
tr:last-child td{border-bottom:0}.active{background:#e7f7f2}.tools{margin:16px 0;font-size:14px}
.tools>input{width:160px}.tools select{flex:1;max-width:245px}.tools select,.tools input{min-width:min(140px,100%)}
.tools button,#restore,.pager button,#alternate{font-size:13px}
#rows button{border:0;background:transparent;padding:4px 1px;color:var(--teal);text-decoration:underline;text-underline-offset:4px}
#rows tr:hover{background:#f1f8f7}#rows td:last-child{white-space:normal;min-width:120px;font-size:13px}
.pager{margin-top:13px;font-size:14px}.rule{border-top:1px solid var(--line);margin-top:12px;padding-top:10px}
#delta{font-size:14px}.breakdown{display:flex;gap:6px 14px;flex-wrap:wrap;margin:9px 0 6px;font-size:14px}
#inspect{scroll-margin-top:14px}#rows button[aria-pressed=true]{font-weight:700}
#how{margin:20px 0;padding:0 4px 22px}#how p{margin-top:7px;font-size:14px;color:var(--sub)}
#how strong{color:var(--ink)}[hidden]{display:none!important}
@media(max-width:920px){.grid{grid-template-columns:1fr}.summary{grid-template-columns:1fr}.summary .stats{justify-content:flex-start;gap:14px 30px}
#plot{max-width:630px;margin:4px auto}.section{grid-template-columns:minmax(125px,27%) 1fr}.tools select{max-width:100%}}
@media(max-width:520px){main,.bar{width:94%}.bar{padding:10px 0}main{padding-top:16px}
.panel,.summary{padding:14px}.summary .stats{gap:10px 19px}.summary .stat{min-width:95px}
h2{font-size:17px}.tools>*{flex:1 1 42%}.tools select{flex-basis:42%}
.section{grid-template-columns:34% 1fr;gap:10px}.section b{font-size:15px}.section .note{font-size:12px}
#checks td,#checks th{padding:6px 4px;font-size:12px}.legend{gap:5px 12px}
.bar button,.tools button{padding:6px 8px}.mode{font-size:14px}#query{width:100%}}
@media print{body{background:white;font-size:10pt}header,.summary,.summary.none{background:white;color:#142f3d}
.summary dt,.summary p,.summary small,.summary.none dt,.summary.none small{color:inherit}
.bar button,.tools,.pager button,#restore,#alternate{display:none}
main,.bar{width:100%}.panel,.summary{padding:10px}.grid{display:block}.grid>div{margin:10px 0}
.summary,.panel:not(#catalog),tr{break-inside:avoid}#plot{max-width:450px;margin:auto}
.scroll{overflow:visible}td,th,#rows td:last-child{font-size:8pt;padding:5px 3px}#rows button{font-size:8pt}}
"""


# Course studies omit both the rates and all cost-specific presentation logic.
_ENGINEERING = r"""
function priority(row) { return '¥' + (row.cost.total_fen / 100).toFixed(2) }
function breakdown(row, parent) {
    const c=row.cost, rates=q.prices[row.section]
    for (const [key, label] of [['stock_fen',L('材料','Stock')],['cut_fen',L('切断','Cut')],
          ['deburr_fen',L('去毛刺','Deburr')],['total_fen',L('合计','Total')]]) {
        add(parent, key==='total_fen'?'strong':'span', label+' ¥'+(c[key]/100).toFixed(2))
    }
    add(parent,'small',L('来源 ','Source ')+q.prices.source+' · '+L('料价 ','Stock ')+
        '¥'+(rates.stock_fen_per_kg/100).toFixed(2)+'/kg · '+L('每轮廓 ','Per contour ')+
        '¥'+(rates.deburr_fen_per_contour/100).toFixed(2))
}
const first=()=>L('总成本','Total cost')
const policy=()=>L('先比较总成本，再比较质量、刚度和编号。金额为输入费率估算，未计损耗、运输和税费。',
    'Prefer lower total cost, then lower mass, greater stiffness and ID order. Estimates exclude scrap, freight and tax.')
const difference=(a,b)=> L('成本 ','Cost ')+signed((a.cost.total_fen-b.cost.total_fen)/100)+' CNY'
const firstNumber=row=>row.cost.total_fen
"""

_COURSE = r"""
const tuple=row=>['parts','joints','operations','inner_contours'].map(k=>row.complexity[k])
function priority(row) { return tuple(row).join(' · ') }
function breakdown(row, parent) {
    const labels=L(['零件','连接','工序','内轮廓'],['Parts','Joints','Operations','Inner contours'])
    tuple(row).forEach((n,i)=>add(parent,'span',labels[i]+' '+n))
    add(parent,'small',row.wall_mm?L('切断，内外轮廓分别去毛刺','Cut and deburr both contours'):
        L('切断，外轮廓去毛刺','Cut and deburr the outer contour'))
}
const first=()=>L('简易程度','Complexity')
const policy=()=>L('依次选零件、连接、工序和内轮廓更少的方案。仍相同时，优先质量低、刚度高，再按编号排序。',
    'Minimize parts, joints, operations and inner contours in that order. Break ties by lower mass, greater stiffness and ID.')
const difference=(a,b)=> L('工序 ','Operations ')+signed(a.complexity.operations-b.complexity.operations)
const firstNumber=row=>row.complexity.operations
"""

_SCRIPT = r"""
'use strict'
const $=id=>document.getElementById(id)
const {request:q,result:r}=JSON.parse($('dataset').textContent)
const rows=r.candidates
const winner=rows.find(row=>row.id===r.recommended)
const alt=winner && (rows.find(row=>row.feasible && row.section!==winner.section) ||
    rows.find(row=>row.feasible && row!==winner))
const pageSize=12
let page=0, selected=winner || rows[0], en=false
const L=(cn,eng)=>en?eng:cn
const n=v=>Number(v.toPrecision(6)).toString()
const signed=v=>(v>0?'+':'')+n(v)
const section=row=>row.wall_mm ? L('矩形管','Tube') : L('实心矩形','Solid')
const dims=row=>row.width_x_mm+' × '+row.height_y_mm+(row.wall_mm?' × '+row.wall_mm:'')+' mm'
function add(parent,tag,text='',cl='') {
    const el=document.createElement(tag)
    el.textContent=text
    if(cl) el.className=cl
    parent.append(el)
    return el
}
function svg(node,tag,attrs,txt='') {
    const el=document.createElementNS('http://www.w3.org/2000/svg',tag)
    for(const [k,v] of Object.entries(attrs)) el.setAttribute(k,v)
    el.textContent=txt
    node.append(el)
    return el
}
function label(node,x,y,text,anchor='middle',size=12) {
    svg(node,'text',{x,y,'text-anchor':anchor,fill:'#3d5b67','font-size':size},text)
}
function line(node,x1,y1,x2,y2,stroke='#d6e2e2') {
    svg(node,'line',{x1,y1,x2,y2,stroke})
}
function checkName(key) {
    return {
        max_mass_kg:L('质量','Mass'),max_stress_MPa:L('弯应力','Stress'),
        max_deflection_mm:L('端挠度','Tip travel'),min_stiffness_N_mm:L('刚度','Stiffness'),
        min_frequency_Hz:L('基频','Frequency'),min_buckling_factor:L('屈曲系数','Buckling factor')
    }[key]
}
const units={max_mass_kg:'kg',max_stress_MPa:'MPa',max_deflection_mm:'mm',
    min_stiffness_N_mm:'N/mm',min_frequency_Hz:'Hz',min_buckling_factor:''}
function status(row) {
    if(!row.feasible) return L('淘汰','Rejected')
    if(row===winner) return L('推荐','Recommended')
    return row.pareto?'Pareto':L('可行','Feasible')
}
function selectRow(row,focus) {
    selected=row
    inspect()
    plot()
    table()
    if(focus) {
        $('inspect').focus({preventScroll:true})
        $('inspect').scrollIntoView({block:'nearest'})
    }
}
function plot() {
    const p=$('plot')
    p.replaceChildren()
    const width=Math.min(650,Math.max(280,Math.round(p.clientWidth))), height=width<420?240:273
    const left=width<420?59:74, right=width-29, bottom=height-40, top=28
    p.setAttribute('viewBox','0 0 '+width+' '+height)
    const xs=rows.map(row=>row.metrics.mass_kg), ys=rows.map(row=>row.metrics.stiffness_N_mm)
    const maxX=Math.max(...xs)*1.04, maxY=Math.max(...ys)*1.04
    const px=i=>left+xs[i]/maxX*(right-left), py=i=>bottom-ys[i]/maxY*(bottom-top)
    label(p,0,12,L('刚度','Stiffness')+'  N/mm','start')
    label(p,right,height-2,L('质量','Mass')+'  kg','end')
    const fmt=v=>Number(v.toPrecision(3)).toString()
    const ticks=width<420?3:5
    for(let k=0;k<=ticks;k++) {
        const x=left+(right-left)*k/ticks, y=bottom-(bottom-top)*k/ticks
        line(p,x,top,x,bottom)
        label(p,x,bottom+17,fmt(maxX*k/ticks))
        line(p,left,y,right,y)
        label(p,left-7,y+4,fmt(maxY*k/ticks),'end')
    }
    for(let layer=0;layer<3;layer++) {
        rows.forEach((row,i)=>{
            if((row.pareto?2:row.feasible?1:0)!==layer) return
            const mark=svg(p,'circle',{cx:px(i),cy:py(i),r:[2.8,3.2,4][layer],
                fill:['#ced9da','#7892a1','#007d70'][layer],'data-i':i})
            svg(mark,'title',{},row.id+' · '+n(xs[i])+' kg · '+n(ys[i])+' N/mm · '+priority(row))
        })
    }
    const ix=rows.indexOf(selected)
    svg(p,'rect',{x:-5,y:-5,width:10,height:10,fill:'#e16720',stroke:'#fff','stroke-width':1.5,
        transform:'translate('+px(ix)+' '+py(ix)+') rotate(45)','pointer-events':'none'})
}
function shape(row) {
    const p=$('shape')
    p.replaceChildren()
    p.setAttribute('aria-label',section(row)+' '+dims(row))
    const s=100/Math.max(row.width_x_mm,row.height_y_mm)
    const b=s*row.width_x_mm,h=s*row.height_y_mm,t=s*row.wall_mm
    const x=87-b/2,y=63-h/2
    svg(p,'rect',{x,y,width:b,height:h,fill:'#0b756e'})
    if(t) svg(p,'rect',{x:x+t,y:y+t,width:b-2*t,height:h-2*t,fill:'#fff'})
    line(p,x,127,x+b,127,'#597881')
    for (const X of [x,x+b]) line(p,X,y+h+4,X,131,'#597881')
    label(p,87,144,'X '+row.width_x_mm,'middle',13)
    line(p,24,y,24,y+h,'#597881')
    for(const Y of [y,y+h]) line(p,20,Y,x-3,Y,'#597881')
    svg(p,'text',{x:13,y:63,transform:'rotate(-90 13 63)','text-anchor':'middle',
        fill:'#3d5b67','font-size':13},'Y '+row.height_y_mm)
}
function inspect() {
    const row=selected,m=row.metrics
    $('selection').textContent=row.id
    $('badge').textContent=status(row)
    $('badge').className=row.feasible?'badge':'badge bad'
    $('section').textContent=section(row)+' · '+dims(row)
    $('properties').textContent='A '+n(m.area_mm2)+' mm² · '+n(m.weight_N)+' N · '+
        L('弱向 ','Weak direction ')+row.weak_axis.toUpperCase()
    $('inertia').textContent='Ix '+n(m.Ix_mm4)+' · Iy '+n(m.Iy_mm4)+' mm⁴ · Pcr '+n(m.critical_load_N)+' N'
    shape(row)
    $('breakdown').replaceChildren()
    breakdown(row,$('breakdown'))
    $('restore').hidden=!winner || row===winner
    $('alternate').hidden=!alt || row===alt
    $('alternate').textContent=L('对照 ','Compare ')+(alt?alt.id:'')
    $('delta').textContent=!row.feasible?L('未通过 · ','Failed · ')+row.reasons.map(checkName).join(' / '):
        row===winner ? L('满足全部约束，按当前用途排在首位。','Passes all limits and ranks first for this use.') :
        L('相比推荐项 · ','Versus selection · ')+difference(row,winner)+'  ·  '+
        signed(m.mass_kg-winner.metrics.mass_kg)+' kg  ·  '+
        signed(m.stiffness_N_mm-winner.metrics.stiffness_N_mm)+' N/mm'
    $('delta').className=row.feasible?'good':'bad'
    const body=$('checks')
    body.replaceChildren()
    for(const c of row.checks) {
        const tr=add(body,'tr')
        add(tr,'td',checkName(c.key)+' '+units[c.key])
        add(tr,'td',n(c.actual)).title=String(c.actual)
        add(tr,'td',(c.op==='<='?'≤ ':'≥ ')+n(c.limit)).title=String(c.limit)
        add(tr,'td',(c.passed?'✓ ':'× ')+signed(c.margin),c.passed?'good':'bad').title=String(c.margin)
    }
}
function options(id,choices) {
    const el=$(id), old=el.value
    el.replaceChildren()
    for(const [key,label] of choices) add(el,'option',label).value=key
    if(choices.some(([key])=>key===old)) el.value=old
}
function controls() {
    options('status',[['',L('全部状态','All states')],['front','Pareto'],['yes',L('可行','Feasible')],['no',L('淘汰','Rejected')]])
    options('type',[['',L('全部截面','All sections')],['solid',L('实心矩形','Solid')],['tube',L('矩形管','Tube')]])
    const reasons=[['',L('全部原因','All reasons')]]
    for(const key of Object.keys(units)) {
        const count=rows.filter(row=>row.reasons.includes(key)).length
        if(count) reasons.push([key,checkName(key)+' · '+count])
    }
    options('reason',reasons)
    options('sort',[['',L('决策顺序','Decision order')],['i',L('迭代顺序','Iteration')],['m',L('质量 ↑','Mass ↑')],
        ['k',L('刚度 ↓','Stiffness ↓')],['p',first()+' ↑']])
}
function table() {
    const query=$('query').value.trim().toLowerCase(), reason=$('reason').value, type=$('type').value
    const state=$('status').value
    const matches=rows.filter(row=>(!query || row.id.toLowerCase().includes(query)) &&
        (!type || row.section===type) && (!reason || row.reasons.includes(reason)) &&
        (!state || (state==='front'?row.pareto:state==='yes'?row.feasible:!row.feasible)))
    const key={i:r=>r.iteration,m:r=>r.metrics.mass_kg,k:r=>-r.metrics.stiffness_N_mm,p:firstNumber}[$('sort').value]
    if(key) matches.sort((a,b)=>key(a)-key(b))
    const pages=Math.ceil(matches.length/pageSize)
    page=Math.max(0,Math.min(page,pages-1))
    $('count').textContent=matches.length+' / '+rows.length
    $('page').textContent=(pages?page+1:0)+' / '+pages
    $('prev').disabled=page===0
    $('next').disabled=page+1>=pages
    const body=$('rows')
    body.replaceChildren()
    if(!matches.length) add(add(body,'tr'),'td',L('没有匹配项，请调整筛选条件。','No matches. Change the filters.')).colSpan=8
    for(const row of matches.slice(page*pageSize,(page+1)*pageSize)) {
        const tr=add(body,'tr','',''+(row===selected?'active':''))
        const btn=add(add(tr,'td'),'button',row.id)
        btn.setAttribute('aria-pressed',String(row===selected))
        btn.addEventListener('click',()=>selectRow(row,true))
        add(tr,'td',row.iteration)
        add(tr,'td',dims(row))
        add(tr,'td',n(row.metrics.mass_kg))
        add(tr,'td',n(row.metrics.stiffness_N_mm))
        add(tr,'td',priority(row))
        add(tr,'td',status(row),row.feasible?'good':'bad')
        add(tr,'td',row.reasons.map(checkName).join(' / ')||'—')
    }
}
function show() {
    document.documentElement.lang=en?'en':'zh-CN'
    for(const el of document.querySelectorAll('[data-cn]')) el.textContent=L(el.dataset.cn,el.dataset.en)
    for(const el of document.querySelectorAll('[data-aria]')) el.setAttribute('aria-label',L(el.dataset.aria,el.dataset.label))
    $('query').placeholder=L('搜索截面编号','Search by ID')
    $('lang').textContent=L('English','中文')
    $('first').textContent=first()
    $('policy').textContent=policy()
    $('frontier').textContent=L('绿色为三目标 Pareto 前沿。图中只画出质量与刚度，第三项是','Green marks the 3-objective Pareto set. The third objective, outside this projection, is ')+
        first()+L('。若想改善任一目标，就须牺牲至少一个其他目标。','. On the frontier, improving one objective requires giving up another.')
    controls()
    inspect()
    plot()
    table()
}
$('lang').onclick=()=>{en=!en;show()}
$('restore').onclick=()=>selectRow(winner,false)
$('alternate').onclick=()=>selectRow(alt,false)
$('print').onclick=()=>window.print()
$('plot').onclick=e=>{
    if(e.target.hasAttribute('data-i')) selectRow(rows[Number(e.target.dataset.i)],false)
}
$('prev').onclick=()=>{page--;table()}
$('next').onclick=()=>{page++;table()}
for(const id of ['query','status','type','reason','sort']) $(id).oninput=()=>{page=0;table()}
$('reset').onclick=()=>{
    for(const id of ['query','status','type','reason','sort']) $(id).value=''
    page=0
    table()
}
window.addEventListener('resize',plot)
show()
"""


def _label(zh, en):
    return f'<span data-cn="{escape(zh)}" data-en="{escape(en)}">{escape(zh)}</span>'


def _aria(zh, en):
    return f'aria-label="{escape(zh)}" data-aria="{escape(zh)}" data-label="{escape(en)}"'


def _stat(title, data):
    return f'<div class="stat"><dt>{title}</dt><dd>{data}</dd></div>'


def _overview(r):
    count, total = r["feasible_count"], r["total"]
    stats = _stat(_label("可行 / 总数", "Feasible / total"), f"{count} / {total}")
    stats += _stat(_label("Pareto 前沿", "Pareto set"), str(r["pareto_count"]))
    if not count:
        title = _label("无可行方案", "No feasible design")
        subtitle = _label("没有推荐项", "No recommendation")
        text = _label("下方展示未通过的样本。可按约束筛选，检查哪些要求与当前尺寸范围冲突。",
                      "Shown below is a rejected example. Filter by constraint to review conflicts with the grid.")
    else:
        row, recheck = r["candidates"][0], r["recheck"]
        m, c = row["metrics"], row["complexity"]
        title = escape(row["id"])
        subtitle = _label("推荐矩形管", "Recommended tube") if row["wall_mm"] else _label("推荐实心矩形", "Recommended solid")
        stats += _stat(_label("质量", "Mass"), f'{m["mass_kg"]:.6g} <small>kg</small>')
        stats += _stat(_label("端部刚度", "Tip stiffness"), f'{m["stiffness_N_mm"]:.6g} <small>N/mm</small>')
        if r["mode"] == "course":
            stats += _stat(_label("工序", "Operations"), escape(str(c["operations"])))
        else:
            stats += _stat(_label("估算成本", "Est. cost"), f'¥{row["cost"]["total_fen"]/100:.2f}')
        error = f'{recheck["max_relative_error"]:.3g}'
        text = _label(f'推荐项经 {recheck["elements"]} 单元梁模型复算，最大相对误差 {error}。',
                      f'{recheck["elements"]}-element beam recheck for the recommendation. Maximum relative error {error}.')
    return (f'<section class="summary{"" if count else " none"}">'
            f'<div><small>{subtitle}</small><h2>{title}</h2></div>'
            f'<dl class="stats">{stats}</dl><p>{text}</p></section>')


def _digest(text):
    return b64encode(sha256(text.encode("utf-8")).digest()).decode("ascii")


def render(request: dict, result: dict) -> str:
    """Return self-contained HTML. Never recompute the optimizer's choice in JavaScript."""
    r = result
    rows = r["candidates"]
    mode = r["mode"]
    course = mode == "course"
    front = [row["id"] for row in rows if row["pareto"]]
    count = sum(row["feasible"] for row in rows)
    if (not rows or r["total"] != len(rows) or r["feasible_count"] != count
            or mode not in ("engineering", "course") or request["mode"] != mode
            or any(("cost" in row) == course for row in rows)
            or r["pareto_count"] != len(front) or r["pareto"] != front
            or any(row["pareto"] and not row["feasible"] for row in rows)
            or r["status"] != ("PASS" if count else "FAIL")
            or r["recommended"] != (rows[0]["id"] if count else None)
            or (count and (not rows[0]["pareto"] or not r["recheck"] or not r["recheck"]["passed"]
                           or r["recheck"]["id"] != r["recommended"]))
            or (not count and r["recheck"] is not None)):
        raise ValueError("inconsistent optimization report")
    q = {k: v for k, v in request.items() if not (course and k == "prices")}
    data = dumps({"request": q, "result": r}, ensure_ascii=True, sort_keys=True,
                 allow_nan=False, separators=(",", ":"))
    # Protect script raw text even if future input policies permit HTML in identifiers.
    data = data.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    script = (_COURSE if course else _ENGINEERING) + _SCRIPT
    label = _label("课程设计", "Coursework") if course else _label("工程设计", "Engineering")
    mat = q["material"]
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-{_digest(_STYLE)}'; script-src 'sha256-{_digest(script)}'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>悬臂截面优化 · Cantilever design | MechRunbook</title><style>{_STYLE}</style></head>
<body><header><div class="bar"><span class="brand">MechRunbook</span>
<div><button id="lang">English</button> <button id="print">{_label("打印", "Print")}</button></div></div></header>
<main><div class="line"><h1>{_label("悬臂截面优化", "Cantilever section design")}</h1>
<span class="mode">{label}</span></div>
<p class="note">L = {escape(str(q["length_mm"]))} mm　·　Fy = {escape(str(q["force_y_N"]))} N　·　
{_label("独立轴压", "Separate axial load")} {escape(str(q["compression_N"]))} N　·　
E = {escape(str(mat["E_MPa"]))} MPa　·　ρ = {escape(str(mat["density_kg_m3"]))} kg/m³</p>
{_overview(r)}
<noscript>启用本地 JavaScript 可浏览各项校核。 Enable local JavaScript to explore the candidates.</noscript>
<section class="grid"><div class="panel"><h2>{_label("质量与刚度", "Mass and stiffness")}</h2>
<div class="legend"><span class="out">{_label("淘汰", "Rejected")}</span><span>{_label("其他可行项", "Other feasible")}</span>
<span class="hot">Pareto</span><span class="pick">{_label("当前查看", "Inspecting")}</span></div>
<svg id="plot" role="img" {_aria("全部候选散点图", "All candidates")}></svg>
<p class="note">{_label("点选散点或下表编号可查看截面，重叠点可用编号区分。", "Select a point or ID to inspect a section. Use IDs for overlapping points.")}</p>
<p id="frontier" class="note"></p><h3 class="rule">{_label("推荐规则", "Decision rule")}</h3>
<p id="policy" class="description"></p></div>
<div class="panel" id="inspect" tabindex="-1"><div class="line"><h2 id="selection" aria-live="polite"></h2>
<span id="badge"></span></div><div class="section">
<svg id="shape" viewBox="0 0 155 150" role="img"></svg><div>
<b id="section"></b><p class="note" id="properties"></p><p class="note" id="inertia"></p></div></div>
<div id="breakdown" class="breakdown"></div>
<div class="scroll"><table><thead><tr><th>{_label("约束", "Constraint")}</th><th>{_label("实算", "Actual")}</th>
<th>{_label("要求", "Limit")}</th><th>{_label("裕量", "Margin")}</th></tr></thead><tbody id="checks"></tbody></table></div>
<div class="line rule"><div id="delta" role="status"></div><div>
<button hidden id="restore">{_label("返回推荐项", "Back to recommendation")}</button>
<button hidden id="alternate"></button></div></div></div></section>
<section class="panel" id="catalog"><div class="line"><h2>{_label("候选明细", "Candidates")}</h2>
<span id="count" role="status"></span></div><div class="tools">
<input id="query" type="search" {_aria("搜索编号", "Search by ID")}>
<select id="type" {_aria("截面", "Section")}></select>
<select id="status" {_aria("可行性", "Feasibility")}></select>
<select id="reason" {_aria("淘汰原因", "Rejection reason")}></select>
<select id="sort" {_aria("排序", "Sort order")}></select>
<button id="reset">{_label("重置筛选", "Reset filters")}</button></div>
<div class="scroll"><table><thead><tr><th>{_label("编号", "ID")}</th><th>{_label("迭代", "Iteration")}</th>
<th>{_label("宽 × 高 × 壁厚", "Width × height × wall")}</th><th>{_label("质量", "Mass")} kg</th>
<th>{_label("刚度", "Stiffness")} N/mm</th><th id="first"></th><th>{_label("状态", "State")}</th>
<th>{_label("淘汰原因", "Failed constraints")}</th></tr></thead><tbody id="rows"></tbody></table></div>
<div class="pager"><button id="prev">{_label("上一页", "Previous")}</button>
<span id="page" role="status"></span><button id="next">{_label("下一页", "Next")}</button></div></section>
<footer id="how"><strong>{_label("适用范围", "Scope")}</strong>
<p>{_label("按未舍入值检查六项约束，裕量为正或零时通过。等截面梁沿 Z 轴，根部固支。Y 向端载、自由振动和轴压屈曲分别计算。", "All six checks use unrounded values. Zero or positive margin passes. The beam is fixed at Z = 0. Tip loading along Y, free vibration and axial buckling are separate cases.")}</p>
<p>{_label("仅比较输入网格中的候选。薄壁局部屈曲、圆角和连接需另验。打印仅包含当前页。", "Only the supplied grid is searched. Check local wall buckling, corner radii and joints separately. Printing includes the current page only.")}</p>
</footer></main><script id="dataset" type="application/json">{data}</script><script>{script}</script></body></html>"""
