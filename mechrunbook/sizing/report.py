"""Self-contained Chinese sizing report. Render supplied results without re-ranking."""
from base64 import b64encode
from collections import Counter
from hashlib import sha256
from html import escape
from json import dumps

from .report_ui import CSS, SCRIPT


_PARTS = {"motor": "电机", "screw": "丝杠", "bearing": "固定端轴承组", "reducer": "减速器"}
_PHASES = {
    "forward_accel": "去程加速", "forward_cruise": "去程匀速", "forward_decel": "去程减速",
    "far_dwell": "远端停留", "return_accel": "回程加速", "return_cruise": "回程匀速",
    "return_decel": "回程减速", "home_dwell": "原点停留",
}
_CHECKS = {
    "motor_interface": "电机轴与减速器输入孔", "screw_interface": "丝杠驱动端与减速器输出孔",
    "bearing_interface": "丝杠轴颈与轴承内孔", "motor_speed": "电机转速",
    "motor_peak": "电机峰值转矩", "motor_rms": "电机均方根转矩", "motor_inertia": "负载惯量比",
    "screw_speed": "丝杠转速", "screw_dn": "丝杠 DN 值", "screw_critical": "丝杠临界转速折减",
    "screw_buckling": "丝杠压杆稳定性", "screw_static": "丝杠静载荷", "screw_life": "丝杠基本寿命",
    "bearing_speed": "轴承转速", "bearing_static": "轴承静载荷", "bearing_life": "轴承基本寿命",
    "reducer_speed": "减速器输入转速", "reducer_peak": "减速器输出峰值转矩",
    "reducer_rms": "减速器输出均方根转矩",
}
_METRICS = {
    "screw_rpm": "丝杠峰值转速 / rpm", "motor_rpm": "电机峰值转速 / rpm",
    "screw_kg_m2": "丝杠转动惯量 / kg·m²", "reflected_kg_m2": "外部折算惯量 / kg·m²",
    "inertia_ratio": "负载惯量比", "motor_peak_nm": "电机峰值转矩 / N·m",
    "motor_rms_nm": "电机均方根转矩 / N·m", "output_peak_nm": "输出峰值转矩 / N·m",
    "output_rms_nm": "输出均方根转矩 / N·m", "peak_axial_n": "轴向力峰值 / N",
    "screw_eq_n": "丝杠当量动载荷 / N", "bearing_eq_n": "轴承当量动载荷 / N",
    "bearing_static_n": "轴承当量静载荷峰值 / N", "critical_rpm": "一阶临界转速 / rpm",
    "euler_n": "欧拉临界载荷 / N", "screw_life_h": "丝杠 L₁₀ / h",
    "bearing_life_h": "轴承 L₁₀ / h", "mean_screw_rpm": "丝杠等效平均转速 / rpm",
}
_FIELDS = {
    "cost_points": "成本分", "shaft_mm": "轴径 mm", "rotor_kg_m2": "转子惯量 kg·m²",
    "max_rpm": "转速上限 rpm", "continuous_nm": "连续转矩 N·m", "peak_nm": "峰值转矩 N·m",
    "max_inertia_ratio": "惯量比上限", "diameter_mm": "公称直径 mm", "root_mm": "底径 mm",
    "lead_mm": "导程 mm", "journal_mm": "支承轴颈 mm", "drive_mm": "驱动端直径 mm",
    "eta_drive": "正驱效率", "eta_back": "反拖效率", "dn_mm_rpm": "DN 限值 mm·rpm",
    "dynamic_n": "额定动载荷 N", "static_n": "额定静载荷 N", "bore_mm": "内孔 mm",
    "x": "动载 X", "y": "动载 Y", "x0": "静载 X₀", "y0": "静载 Y₀",
    "ratio": "减速比", "input_mm": "输入孔 mm", "output_mm": "输出孔 mm",
    "input_kg_m2": "输入惯量 kg·m²", "max_input_rpm": "输入转速上限 rpm",
}


def _number(x):
    return f"{x:.6g}"


def _motion(motion):
    """Plot signed velocity and preserve true acceleration and dwell durations."""
    cycle, speed = motion["cycle_s"], motion["peak_mm_s"]
    points = ["54,79"]
    bands, markers = [], []
    t = 0
    for phase in motion["phases"]:
        x0 = 54 + 484*t/cycle
        t += phase["duration_s"]
        x = 54 + 484*t/cycle
        y = 79 - 52*phase["end_mm_s"]/speed
        points.append(f"{x:.4f},{y:.4f}")
        name = _PHASES[phase["name"]]
        color = "#edf3f5" if phase["name"].endswith("dwell") else "transparent"
        bands.append(f'<rect x="{x0:.4f}" y="18" width="{x-x0:.4f}" height="122" fill="{color}">'
                     f'<title>{name} · {_number(phase["duration_s"])} s</title></rect>')
        markers.append(f'<circle cx="{x:.4f}" cy="{y:.4f}" r="3" fill="#0b796f"/>')
    grid = "".join(f'<path d="M54 {y}H538" stroke="#bed1d8" stroke-dasharray="4 3"/>'
                   f'<text x="48" y="{y+4}" text-anchor="end">{v:.5g}</text>'
                   for y, v in ((27, speed), (79, 0), (131, -speed)))
    ticks = "".join(f'<text x="{54+121*i}" y="158" text-anchor="middle">{cycle*i/4:.4g}</text>'
                    for i in range(5))
    coords = " ".join(points)
    return f"""<svg class="velocity" viewBox="0 0 580 168" role="img" aria-label="带符号的速度时间图">
      <text x="54" y="12">mm/s</text><text x="565" y="158">s</text>
      {''.join(bands)}{grid}{ticks}
      <polygon points="{coords}" fill="#13a999" opacity=".12"/>
      <polyline points="{coords}" fill="none" stroke="#08776c" stroke-width="3" stroke-linejoin="round"/>
      {''.join(markers)}</svg>"""


def _duty(d, motion):
    items = (
        ("单程行程", d["stroke_mm"], "mm"), ("移动质量", d["mass_kg"], "kg"),
        ("限速", d["speed_mm_s"], "mm/s"), ("加速度", d["accel_mm_s2"], "mm/s²"),
        ("每端停留", d["dwell_s"], "s"), ("支承跨距", d["span_mm"], "mm"),
        ("去程阻力", d["forward_n"], "N"), ("回程阻力", d["return_n"], "N"),
        ("固定端径向力", d["radial_n"], "N"), ("目标寿命", d["life_h"], "h"),
    )
    data = "".join(f'<div><dt>{title}</dt><dd>{_number(value)} <small>{unit}</small></dd></div>'
                   for title, value, unit in items)
    shape = {"triangle": "三角形", "trapezoid": "梯形"}[motion["shape"]]
    return f"""<section id="duty" class="panel duty">
      <div><h2>水平进给轴工况</h2><dl>{data}</dl></div>
      <div><h2>往复速度 <span class="shape">{shape}</span></h2>
      {_motion(motion)}
      <p class="muted">全周期 <b>{_number(motion["cycle_s"])} s</b>　实际峰速
      <b>{_number(motion["peak_mm_s"])} mm/s</b>　灰带为停留段</p></div></section>"""


def _overview(result, counts):
    rows = result["combinations"]
    n, ok = len(rows), result["feasible_count"]
    if ok:
        first = rows[0]
        ids = "".join(f'<div><dt>{name}</dt><dd>{escape(first["ids"][k])}</dd></div>'
                      for k, name in _PARTS.items())
        worst = max((c for c in first["checks"] if c["utilization"] is not None),
                    key=lambda c: c["utilization"])
        detail = (f'<dl class="parts">{ids}</dl><p class="fine">成本分 <b>{first["cost_points"]:d}</b>'
                  f'　最小数值裕量 <b>{_number(worst["margin_pct"])}%</b> · {_CHECKS[worst["key"]]}</p>')
        title = "首选组合"
    else:
        title = "无可行组合"
        detail = ("<p>当前目录中没有同时满足全部条件的组合，不推荐任何型号。"
                  "先按未通过项筛选，核对接口、实算值和限值，再调整工况或补充目录。</p>"
                  "<p class='fine'>下方组合仅用于排查，排序靠前不表示更接近合格。</p>")
    bars = "".join(
        f'<li><button type="button" data-reason="{escape(key)}"><span>{_CHECKS[key]}</span>'
        f'<meter min="0" max="{n}" value="{amount}"></meter><b>{amount} 组</b></button></li>'
        for key, amount in counts.most_common(3)
    )
    widget = (f'<p>最常见的未通过项 · 可点选筛查</p><ul>{bars}</ul>'
              if bars else '<p>所有组合均通过所列校核。</p>')
    return f"""<section class="summary {'clear' if ok else 'fail'}"><div>
        <div class="eyebrow">计算结论　/　{ok} 组可行　·　{n-ok} 组淘汰</div>
        <h2>{title}</h2>{detail}</div><div class="why">{widget}
        <small>同一组合可有多项不合格。分母为全部 {n} 组。</small></div></section>"""


_BASIS = """
<section class="panel" id="basis"><h2>复算方法与适用范围</h2>
<div class="notes">
<div><h3>运动与载荷</h3>
<p>水平轴对称加减速。行程 S，限速 v₀，加速度幅值 a，每端停留 t₀。峰速 v = min(v₀, √(aS))，
加速时长 tₐ = v/a，匀速时长 t匀 = (S − v²/a)/v，周期 T = 2(2tₐ + t匀 + t₀)。零时长段省略。</p>
<p>去程取正。运动段轴向力 F = m·a段 + 方向符号 × 阻力，停留段不计保持转矩。
速度、长度和加速度代入动力学公式前统一换成 m/s、m 和 m/s²。</p></div>
<div><h3>两级传动与电机</h3>
<p>丝杠导程 p，减速比 i = 电机转速 / 丝杠转速。nₛ = 60v/p，αₛ = 2πa段/p。
正驱除以正驱效率，反拖乘以反拖效率。丝杠和减速器分别按传递转矩与段转速的相对符号判向。</p>
<p>轴向折算转矩为 Fp/(2π) 经丝杠效率修正。再加 Jₛαₛ 得减速器输出转矩。
输出转矩除以 i、经减速器效率修正后，再加 (J输入 + J转子)iαₛ 得电机转矩。
峰值取绝对值最大值，均方根为 √(Σ Mⱼ²tⱼ/T)，含双端停留。</p></div>
<div><h3>惯量与丝杠稳定性</h3>
<p>均匀实心钢轴，ρ = 7850 kg/m³，E = 210 GPa，跨距 L。公称直径 D 用于 Jₛ = ρπLD⁴/32。
外部折算惯量为 J输入 + [Jₛ + m(p/2π)²]/i²，除以转子惯量后仅用于匹配。</p>
<p>按底径 d 校核两端简支轴，I = πd⁴/64，A = πd²/4。
转速不超过 0.8 × (30π/L²)√[EI/(ρA)]。两向最大绝对轴向力按压载校核，限值为 π²EI/(2L²)。
另校核丝杠转速与 D·nₛ，后者的 D 用 mm。</p></div>
<div><h3>额定容量与基本寿命</h3>
<p>固定端为成对轴承的等效单元。径向力 Fᵣ 含自重。动载 P = max(Fᵣ, XFᵣ + Y|F|)，
静载改用 X₀、Y₀。另一端轴向浮动，假设其径向力与转速已单独校核。丝杠与轴承的静载不得超过各自静额定值的一半。</p>
<p>丝杠用 |F|，轴承用 P。各段绝对转数 Nⱼ 加权，Pₑ = ∛(Σ Pⱼ³Nⱼ / Σ Nⱼ)。
平均转速 n̄ = 60Σ Nⱼ / T。球类基本寿命 L₁₀ = 10⁶(C/Pₑ)³/(60n̄) 小时，按重复全周期计时。</p></div>
</div>
<p class="caution">来源为输入文件中的演示目录（illustrative）。成本分用于相对排序，无报价含义。
假设额定转速范围内可恒转矩运行。接口仅核对公称直径，未核对公差、键、支座、轴向刚度、润滑、
驱动器母线与再生制动能力。采购或制造前须核对厂商曲线并验证整机。</p></section>
"""


def render(request: dict, result: dict) -> str:
    """Build a portable report from a validated request and its engine result."""
    rows = result["combinations"]
    count = sum(row["feasible"] for row in rows)
    if (not rows or len(rows) != result["total"] or count != result["feasible_count"]
            or result["status"] != ("PASS" if count else "FAIL")
            or bool(count) != rows[0]["feasible"] or request["source"] != "illustrative"):
        raise ValueError("unexpected sizing report summary or source")
    counts = Counter(reason for row in rows for reason in row["reasons"])
    options = "".join(f'<option value="{escape(k)}">{_CHECKS[k]} · {n}</option>'
                      for k, n in counts.most_common())
    payload = dumps(dict(request=request, result=result, parts=_PARTS, checks=_CHECKS, phases=_PHASES,
                         metrics=_METRICS, fields=_FIELDS), ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    # Escape the HTML raw-text boundary even if future identifiers allow punctuation.
    payload = payload.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    digest = b64encode(sha256(SCRIPT.encode("utf-8")).digest()).decode("ascii")
    outcome = f"{count} 组可行" if count else "无可行组合"
    action = "点击 A 或 B 进行对比。" if len(rows) > 1 else "本次目录仅有一组。"
    target = "查看 A / B 对比" if len(rows) > 1 else "查看校核结果"
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'unsafe-inline'; script-src 'sha256-{digest}'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>进给轴组合选型 · {outcome} | MechRunbook</title><style>{CSS}</style></head>
<body><header><div class="top"><div class="brand"><span></span>MechRunbook</div>
<nav aria-label="页内导航"><a href="#duty">工况</a><a href="#browse">组合</a>
<a href="#checks">校核</a><a href="#spectrum">载荷谱</a><a href="#basis">方法</a></nav>
<button id="print" type="button">打印报告</button></div></header>
<main><div class="heading"><h1>进给轴组合选型</h1><span>演示数据　/　仅供工程初筛</span></div>
{_overview(result, counts)}
{_duty(request["duty"], result["motion"])}
<noscript>启用本地 JavaScript 可筛选组合并查看逐项校核。当前结论与工况保留在上方。</noscript>
<section id="browse" class="panel"><div class="line"><h2>组合查询</h2>
<span id="count" role="status"></span></div>
<p class="muted">先看可行性，再按成本分、最高数值利用率和部件编号升序排列。{action}</p>
<div class="tools"><input type="search" id="query" placeholder="搜索部件编号，用空格分隔" aria-label="搜索部件编号">
<select id="status" aria-label="可行性"><option value="">全部状态</option><option value="yes">仅可行</option>
<option value="no">仅淘汰</option></select><select id="reason" aria-label="未通过项"><option value="">全部校核项</option>{options}</select>
<button id="reset" type="button">重置筛选</button></div>
<div class="scroll"><table class="catalog"><thead><tr><th>序号</th><th>电机</th><th>丝杠</th><th>轴承组</th>
<th>减速器</th><th>成本分</th><th>最高利用率</th><th>状态</th><th>对比</th></tr></thead>
<tbody id="rows"></tbody></table></div>
<div class="line pages"><a href="#checks">{target} ↓</a>
<div><button id="prev" type="button">上一页</button><span id="page"></span>
<button id="next" type="button">下一页</button></div></div></section>
<section class="panel" id="checks"><div class="line"><h2>逐项校核</h2>
<label><input type="checkbox" id="failOnly"> 只看未通过项</label></div>
<div id="picks" aria-live="polite"></div>
<p class="muted">裕量 = (1 − 利用率) × 100%。上限校核用实算值除以限值，寿命校核用要求值除以实算值。
接口须完全匹配，不计算百分比。判定使用未舍入数值。</p>
<div id="matrix" class="scroll"></div></section>
<section class="panel" id="spectrum"><h2>全周期载荷谱</h2>
<p class="muted">去程为正，行程和丝杠转数取绝对值。轴向折算仅含力传递，输出另含丝杠转动惯量，电机端计入输入级及转子惯量。</p>
<div id="phases" class="scroll"></div></section>
<section class="panel" id="values"><h2>复算数据</h2>
<div class="values"><div id="metrics" class="scroll"></div><div id="parameters" class="scroll"></div></div></section>
{_BASIS}
<footer>MechRunbook　/　离线计算报告　·　{len(rows)} 组组合　·　{outcome}</footer></main>
<script id="dataset" type="application/json">{payload}</script><script>{SCRIPT}</script></body></html>"""
