"""Self-contained, network-free, scaled mechanism sketch for one validated plan."""
import json


def render(spec):
    slide = "rod" in spec["dimensions_mm"]
    return (_HTML.replace("@TITLE@", "曲柄滑块" if slide else "曲柄摇杆")
            .replace("@RESULT@", "滑块内移" if slide else "摇杆绝对角")
            .replace("@NAME@", spec["name"]).replace("@ID@", spec["plan_sha256"][:12])
            .replace("@DIMENSIONS@", json.dumps(spec["dimensions_mm"],allow_nan=False)))


_HTML = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>@TITLE@ · MechRunbook</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f1f4f3;color:#143347;font:15px/1.6 system-ui,"Microsoft YaHei",sans-serif}
main{max-width:1080px;margin:auto;padding:clamp(16px,4vw,48px)}header,.row,footer{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
header{border-bottom:1px solid #b9c9c9;padding-bottom:16px}header b{letter-spacing:2px;font-size:13px}header span{font:12px monospace}
h1{font-size:clamp(28px,5vw,42px);margin:20px 0 0;line-height:1.35}p,footer{color:#476171}p{margin:6px 0 18px}
article,aside{background:white;border:1px solid #d2dedf;border-radius:16px;overflow:hidden}
section{display:grid;grid-template-columns:minmax(0,2.2fr) minmax(225px,1fr);gap:18px}
aside,.control{padding:20px}aside{display:flex;flex-direction:column;justify-content:space-between;gap:16px}
svg{display:block;width:100%}#board{background:#102d41;touch-action:none;user-select:none}
#pin{cursor:grab}#pin:active{cursor:grabbing}button{cursor:pointer;background:white;border:1px solid #c6d4da;border-radius:7px;padding:6px 13px;color:inherit;font:inherit}
button:hover{background:#eaf3f2}input{width:100%;accent-color:#0a756f;margin:17px 0 6px}
output,strong{font:600 30px/1.4 ui-monospace,Consolas,monospace;letter-spacing:-1px}strong{color:#08726a;display:block;font-size:clamp(24px,3.5vw,36px)}
small{font-size:13px;color:#4c6776}.tag{background:#e0eee8;color:#165647;border-radius:50px;padding:5px 12px;font-size:13px}
.legend{display:flex;gap:18px;padding:12px 20px;border-bottom:1px solid #d7e3e5;font-size:13px;flex-wrap:wrap}
i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px}footer{margin-top:18px;font-size:13px}#chart{cursor:crosshair;touch-action:none}
@media(max-width:700px){section{grid-template-columns:1fr}aside{display:grid;grid-template-columns:1fr 1fr;align-items:center}aside div:last-child{grid-column:1/-1}}
@media(max-width:460px){aside{display:block}aside div+div{margin-top:10px}}
</style></head><body><main>
<header><b>MECHRUNBOOK</b><span>@NAME@ / @ID@</span></header>
<div class="row"><h1>@TITLE@</h1><span class="tag">理论运动学 · 1 个自由度</span></div>
<p>拖动橙色曲柄销 A 或滑动下方角度条，观察 B 点和输出曲线。</p>
<section><article>
<svg id="board" viewBox="0 0 660 380" role="img" aria-label="机构简图。橙色为曲柄，浅色为连杆，绿色为输出件。">
<defs><pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse"><path d="M24 0H0V24" fill="none" stroke="#244559"/></pattern></defs>
<rect width="660" height="380" fill="url(#grid)"/>
<g fill="none" stroke="#88aabc" stroke-width="1.4"><path id="ground" stroke-dasharray="6 6"/><circle id="orbit" stroke-dasharray="3 5"/>
<path id="track" stroke="#6fdcc4" stroke-dasharray="4 5" stroke-width="2"/><path id="guide" stroke-width="3"/></g>
<g fill="none" stroke-linecap="round"><path id="support" stroke="#8caaba" stroke-width="6"/>
<path id="output" stroke="#52d6b6" stroke-width="17"/><rect id="block" x="-28" y="-21" width="56" height="42" rx="5" fill="#52d6b6"/>
<path id="rod" stroke="#dbebf3" stroke-width="13"/><path id="crank" stroke="#ffac59" stroke-width="16"/></g>
<g fill="#112e41" stroke="#f6fafc" stroke-width="3"><circle id="O" r="7"/><circle id="D" r="7"/><circle id="B" r="7"/>
<circle id="A" r="8" stroke="#ffac59" stroke-width="5"/></g>
<g fill="white" stroke="#102d41" stroke-width="4" paint-order="stroke" font-family="monospace" font-size="17" font-weight="bold">
<text id="lO">O</text><text id="lA">A</text><text id="lB">B</text><text id="lD">D</text></g>
<circle id="pin" fill="#ffac59" fill-opacity=".12" r="22" stroke="#ffac59" stroke-opacity=".55"/>
</svg>
<div class="legend"><span><i style="background:#fa9a40"></i>曲柄</span><span><i style="background:#9cb4c2"></i>连杆</span><span><i style="background:#13a688"></i>输出件及轨迹</span></div>
<div class="control"><div class="row"><label for="phase">曲柄角</label><output id="q" for="phase"></output>
<div><button id="minus" aria-label="后退十五度">−15°</button> <button id="home">归零</button> <button id="plus" aria-label="前进十五度">+15°</button></div></div>
<input id="phase" type="range" min="0" max="360" step=".1" value="42"><div class="row"><small>0°</small><small>180°</small><small>360°</small></div></div></article>
<aside><div>@RESULT@<strong id="value"></strong><small id="point"></small></div>
<div><small>整周输出 · 点击曲线可定位</small>
<svg id="chart" viewBox="0 0 270 135" aria-label="输出随曲柄角变化">
<path d="M10 12H260 M10 62H260 M10 112H260" stroke="#d6e4e4"/><path id="curve" fill="none" stroke="#098379" stroke-width="2.5"/>
<path id="marker" stroke="#7d96a4" stroke-dasharray="3 3"/><circle id="dot" r="5" fill="#e88727" stroke="white" stroke-width="1.5"/>
<g font-size="11" fill="#486572"><text x="8" y="130">0°</text><text x="122" y="130">180°</text><text x="236" y="130">360°</text></g></svg>
<small id="range"></small></div><div><b>几何尺寸</b><div id="dims"></div></div></aside></section>
<footer>按比例绘制销心位置，杆宽为示意。未连接 CAD，未验证实体干涉、配合或客户端手拖。</footer></main>
<script>
"use strict";
const p=@DIMENSIONS@, slide="rod" in p;
const rad=Math.PI/180;
function solve(q){
  const A=[p.crank*Math.cos(q*rad),p.crank*Math.sin(q*rad)];
  const [x,y]=A;
  if(slide){
    const h=Math.sqrt((p.rod-y)*(p.rod+y));
    return {A,B:[x+h,0],value:2*p.crank*Math.sin(q*rad/2)**2+y*y/(p.rod+h)};
  }
  const u=p.ground-x,s=Math.hypot(u,y),b=p.coupler,c=p.rocker;
  const t=((s-c)*(s+c)+b*b)/(2*s);
  const height=Math.sqrt((b+c+s)*(b+c-s)*(s+b-c)*(s+c-b))/(2*s);
  const B=[x+(t*u+height*y)/s,y+(-t*y+height*u)/s];
  return {A,B,value:Math.atan2(B[1],B[0]-p.ground)/rad};
}
const $=id=>document.getElementById(id);
function attrs(id,data){for(const [k,v] of Object.entries(data)) $(id).setAttribute(k,v)}
const path=(id,points)=>attrs(id,{d:"M"+points.join(" L")});
const circle=(id,[cx,cy])=>attrs(id,{cx,cy});
const series=Array.from({length:361},(_,i)=>solve(i)),values=series.map(d=>d.value);
const unit=slide?" mm":"°",lo=Math.min(...values),hi=Math.max(...values);
const extent=series.flatMap(d=>[d.A,d.B]).concat([[0,0],[p.ground||0,0]]);
function bounds(k){const v=extent.map(a=>a[k]); return [Math.min(...v),Math.max(...v)]}
const [x0,x1]=bounds(0),[y0,y1]=bounds(1),scale=Math.min(536/(x1-x0),268/(y1-y0));
const map=([x,y])=>[330+(x-(x1+x0)/2)*scale,190-(y-(y1+y0)/2)*scale];
const O=map([0,0]),D=map([p.ground||0,0]);
const graph=(q,v)=>[10+250*q/360,112-100*(v-lo)/(hi-lo||1)];
const show=v=>Number(v.toPrecision(6)).toString();
function label(k,pt,dx,dy){circle(k,pt);attrs("l"+k,{x:pt[0]+dx,y:pt[1]+dy})}
label("O",O,-16,33);label("D",D,12,31);
circle("orbit",O);attrs("orbit",{r:p.crank*scale});
path("track",series.map(d=>map(d.B)));path("curve",values.map((v,i)=>graph(i,v)));
path("ground",[[24,O[1]],[636,O[1]]]);
attrs("support",{d:(slide?[O]:[O,D]).map(([x,y])=>"M"+(x-13)+" "+(y+14)+"h26").join("")});
if(slide){
  for(const id of ["D","lD","output"]) attrs(id,{display:"none"});
  const left=map([p.rod-p.crank,0])[0]-38,right=map([p.rod+p.crank,0])[0]+38;
  attrs("guide",{d:[-25,25].map(d=>"M"+left+" "+(O[1]+d)+"H"+right).join("")});
}else attrs("block",{display:"none"});
$("dims").textContent=Object.entries(p).map(([k,v])=>({crank:"曲柄",rod:"连杆",coupler:"连杆",ground:"机架",rocker:"摇杆"})[k]+" "+show(v)+" mm").join(" · ");
$("range").textContent="每 1° 采样范围  "+show(lo)+" – "+show(hi)+unit;
let phase=42;
function draw(q){
  phase=Math.round(q*10)/10;
  if(phase<0||phase>360) phase=(phase%360+360)%360;
  const s=solve(phase),A=map(s.A),B=map(s.B),m=graph(phase,s.value);
  $("phase").value=phase;$("q").textContent=phase.toFixed(1)+"°";
  $("value").textContent=show(s.value)+unit;
  $("point").textContent="B  ("+s.B.map(show).join(", ")+") mm";
  path("crank",[O,A]);path("rod",[A,B]);path("output",[D,B]);
  label("A",A,-7,A[1]>O[1]?35:-20);label("B",B,12,-31);
  attrs("block",{transform:"translate("+B+")"});circle("pin",A);
  path("marker",[[m[0],12],[m[0],112]]);circle("dot",m);
}
function drag(id,svg,action){
  const el=$(id);
  function move(e){
    const point=new DOMPoint(e.clientX,e.clientY).matrixTransform($(svg).getScreenCTM().inverse());
    action(point.x,point.y);
  }
  el.onpointerdown=e=>{el.setPointerCapture(e.pointerId);move(e)};
  el.onpointermove=e=>{if(el.hasPointerCapture(e.pointerId))move(e)};
}
drag("pin","board",(x,y)=>draw(Math.atan2(O[1]-y,x-O[0])/rad));
drag("chart","chart",x=>draw(Math.max(0,Math.min(360,(x-10)*360/250))));
$("phase").oninput=e=>draw(+e.target.value);
$("minus").onclick=()=>draw(phase-15);$("plus").onclick=()=>draw(phase+15);$("home").onclick=()=>draw(0);
draw(phase);
</script></body></html>"""
