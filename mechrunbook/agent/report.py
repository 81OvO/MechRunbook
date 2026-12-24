"""Read-only, bilingual design review for the offline cantilever agent."""
from base64 import b64encode
from hashlib import sha256
from html import escape


_STYLE = """
*{box-sizing:border-box}
:root{--ink:#122f43;--accent:#00685d;--dim:#4b6371;--rule:#cddbe0;--pale:#eef5f6;--rust:#9a3e19}
body{margin:0;background:#f5f7f6;font:15px/1.52 Arial,"Microsoft YaHei",sans-serif;
color:var(--ink);font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
main,.mast{width:min(1160px,94%);margin:auto}
header{background:var(--ink);color:white;border-bottom:4px solid #53b7a0}
.mast,nav,.head,.trialtop,.refs,.stats,.labels{display:flex;align-items:center;gap:10px 20px;flex-wrap:wrap}
.mast,.head,.trialtop,.refs{justify-content:space-between}
.mast{padding:16px 0;font-size:14px}.mast strong{letter-spacing:.08em}.mast span{color:#bceadd}
main{padding:22px 0 34px}
h1,h2,h3,p,ol,figure,dl,dd{margin:0}h1{font-size:clamp(23px,3vw,33px);line-height:1.3}
h2{font-size:20px}h3{font-size:17px}h1 span,h2 span,h3 span,small,dt{font-weight:400;color:var(--dim)}
h1 span,h2 span{font-size:.75em}small,dt,.note,.status{font-size:13px}
a{color:var(--accent);text-underline-offset:4px;text-decoration-thickness:1px}
nav a{font-size:14px;font-weight:bold}a:focus-visible{outline:3px solid #ac5918;outline-offset:3px}
.good{color:var(--accent)}.bad{color:var(--rust)}.idle,.note{color:var(--dim)}
.note{margin-top:8px}.status{font-weight:bold}
.summary,.panel,.trial{background:white;border:1px solid var(--rule);border-radius:8px}
.summary{padding:18px 22px;margin:16px 0;border-left:5px solid var(--accent)}
.summary.stopped{border-left-color:var(--rust)}.verdict{font-size:clamp(19px,2.3vw,25px)}
.lead{flex:1 1 430px}.lead p{margin-top:3px}
.stats{gap:14px 26px}.stats dd{font-size:21px;font-weight:bold}.stats dl{min-width:68px}
ol{list-style:none;display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;padding:13px 0 0;
margin-top:16px;border-top:1px solid var(--rule)}
li{font-size:14px}li b{display:block;font-size:12px;letter-spacing:.04em}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:15px}
.panel,.trial{padding:18px 20px;min-width:0}
svg{display:block;width:100%;max-width:560px;height:auto;margin:7px auto 3px}
figcaption{color:var(--dim);font-size:13px}
.labels{margin:8px 0;font-size:14px;gap:4px 16px}.panel#catalog{margin-top:12px}
.section{margin-top:23px}.section>h2{margin-bottom:9px}
.trial{margin-top:10px;border-left:4px solid var(--accent)}
.trial.rejected{border-left-color:var(--rust)}
.trialtop{gap:6px 15px}.trialtop h3{flex:1 1 220px}
.trial p{margin-top:6px}.trialtop a{font-size:14px}
table{border-collapse:collapse;width:100%;font-size:14px}
td,th{text-align:right;padding:9px 7px;border-bottom:1px solid #dfE8eb}
th{background:var(--pale);font-size:13px;color:#3e5865;font-weight:bold}
th:first-child,td:first-child{text-align:left}tr:last-child td{border:0}
td small{display:block}.limit{white-space:nowrap}
table.checks{margin-top:13px;table-layout:fixed}.checks th:first-child{width:34%}
.checks th:last-child{width:15%}.checks td{padding:10px 6px}
.checks td:first-child{font-weight:bold}.checks th{vertical-align:bottom}
.label{display:block;font-size:12px;font-weight:400}
.choice{background:#e6f5ef}.catalog td:last-child,.catalog th:last-child{text-align:left;width:31%}
#catalog{padding:0;overflow:hidden}.catalog th,.catalog td{padding:10px 14px}
#basis{padding:12px 16px;border-top:1px solid var(--rule)}
#basis p+p{margin-top:7px}.refs{border-top:1px solid #a7b9c1;margin-top:22px;padding-top:16px}
footer p{margin-top:6px;color:var(--dim);font-size:13px}
@media screen and (max-width:990px){
.grid{grid-template-columns:minmax(0,1fr)}.catalog th,.catalog td{padding:8px}
.lead{flex-basis:100%}.stats{gap:10px 30px}ol{grid-template-columns:repeat(auto-fit,minmax(118px,1fr))}}
@media screen and (max-width:640px){
main,.mast{width:93%}main{padding-top:14px}h1 span{display:block;margin-top:4px}
.mast,.head,.trialtop,nav{gap:7px 14px}.mast{font-size:13px}
.panel,.summary,.trial{padding:14px 12px}.summary{margin:12px 0}
.stats{gap:10px 18px}.stats dd{font-size:18px}
table,th,.checks td,.status{font-size:12px}.checks td,.checks th{padding:7px 3px}
td small{font-size:11px}.checks th:first-child{width:32%}.checks th:last-child{width:16%}
.catalog thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
.catalog,.catalog tbody,.catalog tr{display:block}
.catalog tr{border-bottom:1px solid var(--rule);padding:9px 12px}
.catalog td,.catalog td:last-child{width:100%;display:flex;justify-content:space-between;
gap:14px;padding:3px 0;border:none;text-align:right;font-size:13px}
.catalog td::before{content:attr(data-label);color:var(--dim);text-align:left;flex-shrink:0}
#basis{padding:12px}.section{margin-top:18px}.refs{gap:12px}}
@page{size:A4;margin:13mm}
@media print{
body{background:white;font-size:9.5pt}main,.mast{width:100%}main{padding:10px 0}
header,.mast span{background:white;color:var(--ink)}header{border-bottom:1px solid}
.mast{padding:5px 0;font-size:9pt}h1{font-size:17pt}h2,.verdict{font-size:13pt}h3{font-size:10pt}
.grid{display:block}.grid>*{margin-top:8px}.grid figure{max-width:390px;margin:auto}
.panel,.trial,.summary{padding:9px 12px}.summary{margin:9px 0}.stats dd{font-size:11pt}
li,.stats dt,.note,small,.status,figcaption,footer p,.labels,nav a,.trialtop a{font-size:8pt}
td,th,.checks td,.catalog td,.catalog th{font-size:8.5pt;padding:4px 6px}
td small,.label{font-size:8pt;display:inline}.checks td small:before{content:"  "}
.checks th:first-child{width:38%}.section{margin-top:12px}#catalog{overflow:visible}
.summary,.trial,.grid>div,tr,figure,#basis,.refs{break-inside:avoid}
h1,h2,.section>h2{break-after:avoid}a{color:inherit}.refs{margin-top:12px;padding-top:8px}
}
"""

_STOPS = {
    "VERIFIED": ("复核通过", "Verified",
                 "所选方案满足指定工况下的硬约束，图纸供评审。",
                 "The selected design meets the specified checks. Drawings are for review."),
    "EXHAUSTED": ("候选已用尽", "Catalogue exhausted",
                  "给定候选中没有通过全部复核的方案。",
                  "No supplied candidate passed all checks."),
    "BUDGET": ("达到复核次数上限", "Attempt limit reached",
               "仍有候选未经复核，尚不能判定无解。",
               "Unchecked candidates remain. Feasibility is unresolved."),
    "MISSING": ("需求不完整", "Incomplete brief",
                "请补齐以下字段后重新运行。未进行设计或计算。",
                "Supply the missing fields and run again. Design and analysis have not started."),
}
_TASKS = {
    "requirements": "拆解需求 / Brief", "design": "选型 / Design", "verify": "复核 / Verify",
    "correct": "纠错 / Revise", "draw": "出图 / Draw",
}
_METRICS = {
    "max_mass_kg": ("质量", "Mass", "kg"),
    "max_deflection_mm": ("端部挠度", "Tip travel", "mm"),
    "max_stress_MPa": ("根部弯应力", "Root stress", "MPa"),
    "min_frequency_Hz": ("空梁基频", "Bare beam", "Hz"),
    "min_buckling_factor": ("屈曲系数", "Buckling factor", "×"),
}


def _esc(value):
    return escape(str(value))


def _num(x):
    return f"{x:.8g}" if x else "0"


def _money(fen):
    return f"¥{fen//100}.{fen%100:02d}"


def _links(files):
    return '<nav>' + "".join(f'<a href="{key}">{title}</a>' for key, title in files) + '</nav>'


def _stat(key, value):
    return f"<dl><dt>{key}</dt><dd>{_esc(value)}</dd></dl>"


def _summary(spec, result):
    stop = result["stop"]
    title, caption, zh, en = _STOPS[stop]
    ok = stop == "VERIFIED"
    stats = []
    if ok:
        stats.append(_stat("推荐 / Selected", result["recommended"]))
    if stop != "MISSING":
        stats.append(_stat("候选 / Options", result["total"]))
        stats.append(_stat("复核 / Attempts", f'{result["attempt_count"]} / {spec["max_attempts"]}'))
    steps = []
    for task in result["tasks"]:
        status = task["status"]
        cls = {"PASS":"good", "FAIL":"bad", "SKIPPED":"idle"}[status]
        steps.append(f'<li>{_TASKS[task["id"]]}<b class="{cls}">{status}</b></li>')
    return f"""<section class="summary{'' if ok else ' stopped'}" id="decision">
<div class="head"><div class="lead">
<h2 class="verdict {'good' if ok else 'bad'}">{title} · {caption}</h2>
<p>{zh}</p><p class="note" lang="en">{en}</p>
</div><div class="stats">{''.join(stats)}</div></div>
<ol>{''.join(steps)}</ol></section>"""


def _sketch(loads, item):
    """Side view for gravity and end view for signed lateral force."""
    width, height = item["width_mm"], item["thickness_mm"]
    scale = min(94/width, 82/height)
    w, h = max(15, width*scale), max(12, height*scale)
    side = loads["force_x_N"]
    dx = 74 if side > 0 else -74
    tip = (f'<path d="M427 77 h{dx}" stroke="#a34419" stroke-width="2.8" marker-end="url(#tip)"/>'
           if side else "")
    hatch = "".join(f"M35 {y} l-15 14" for y in range(42, 124, 11))
    return f"""<figure>
<svg viewBox="0 0 540 195" role="img" aria-label="固支悬臂与自由端截面 / Cantilever and tip section">
<defs><marker id="tip" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto">
<path d="M0 0 L6 3 L0 6 Z" fill="#a34419"/></marker></defs>
<g font-size="16" fill="#14354a">
<text x="20" y="22">固支 / Fixed</text><text x="292" y="22" text-anchor="end">+Z →</text>
<path d="{hatch}" stroke="#678698" stroke-width="1.5"/>
<path d="M35 36 V133" stroke="#153b4d" stroke-width="4"/>
<rect x="35" y="65" width="255" height="24" fill="#d8ecea" stroke="#164854" stroke-width="2.5"/>
<path d="M35 77 H311" stroke="#567a82" stroke-dasharray="10 4 2 4"/>
<path d="M290 77 V139" stroke="#a34419" stroke-width="2.8" marker-end="url(#tip)"/>
<text x="271" y="119" fill="#953913" text-anchor="end">Fy</text>
<path d="M35 143 V167 M290 150 V167 M35 157 H290" stroke="#28646a" stroke-width="1.5"/>
<path d="M35 157 l12 -3 v6 Z M290 157 l-12 -3 v6 Z" fill="#28646a"/>
<text x="162" y="185" text-anchor="middle">L = {_num(loads['worst_length_mm'])} mm</text>
<path d="M328 18 V185" stroke="#c5d7dc"/>
<text x="427" y="22" text-anchor="middle">截面 / X × Y</text>
<rect x="{427-w/2:.3f}" y="{77-h/2:.3f}" width="{w:.3f}" height="{h:.3f}"
fill="#d8ecea" stroke="#164854" stroke-width="2.5"/>
{tip}<text x="427" y="147" text-anchor="middle" fill="#953913">Fx = {_num(side)} N</text>
<text x="427" y="185" text-anchor="middle">{width} × {height} mm</text>
</g></svg>
<figcaption>有限元坐标，示意图 / FEA axes, schematic · +Y ↑ · +X → (section)</figcaption></figure>"""


def _metric(key):
    zh, en, unit = _METRICS[key]
    return f"{zh} / {en} · {unit}"


def _pair(check):
    measured, limit = check["actual"], check["limit"]
    rounded = _num(measured)
    shown = float(rounded)
    if (shown < limit) != (measured < limit) or (shown > limit) != (measured > limit):
        # Keep rounding from changing the apparent comparison at a boundary.
        rounded = str(measured)
    op = {"<=": "≤", ">=": "≥"}[check["op"]]
    return _esc(rounded), f"{op} {_esc(limit)}"


def _checks(rows):
    body = []
    for check in rows:
        zh, en, unit = _METRICS[check["key"]]
        value, limit = _pair(check)
        state = '<b class="good">PASS</b>' if check["passed"] else '<b class="bad">FAIL</b>'
        body.append(f'<tr><td>{zh}<small>{en} · {unit}</small></td>'
                    f'<td>{value}</td><td>{limit}</td><td>{state}</td></tr>')
    return f"""<table class="checks"><thead><tr>
<th>指标 <span class="label">Metric</span></th>
<th>计算值 <span class="label">Computed</span></th>
<th>硬约束 <span class="label">Limit</span></th>
<th>判定 <span class="label">Result</span></th>
</tr></thead><tbody>{''.join(body)}</tbody></table>"""


def _basis(spec, result):
    loads = result["loads"]
    finish = spec["finish"]
    if result["attempts"]:
        row = result["attempts"][-1]
        item = next(c for c in result["candidates"] if c["id"] == row["id"])
        heading = "最近复核 <span>Last check</span>"
        method = ("质量按十进制体积核算，力学指标取较不利值。 / Decimal mass. Conservative value from theory and FEA for mechanical checks.")
        figure = _sketch(loads, item)
    else:
        row = result["candidates"][0]
        heading = "首项初筛 <span>First screening result</span>"
        method = "公称长度下的解析值。 / Theory at nominal length."
        figure = '<p class="note">无候选进入有限元复核。 / No candidate reached FEA.</p>'
    checks = _checks(row["checks"])
    upper = ("+" if finish["upper_mm"] else "") + _num(finish["upper_mm"])
    return f"""<section class="grid">
<div class="panel"><h2>受力与尺寸 <span>Loads &amp; geometry</span></h2>
{figure}
<div class="labels">
<b>载荷 / Payload　{_esc(spec["task"]["payload_kg"])} kg</b>
<span>Fy = {_num(loads["force_y_N"])} N</span><span>Fx = {_num(loads["force_x_N"])} N</span>
</div>
<p>独立轴压 / Separate thrust　−Z　{_num(loads["compression_N"])} N</p>
<p class="note">公称长 / Nominal　{_num(loads["nominal_length_mm"])} mm
　({_num(finish["lower_mm"])}, {upper})　·　底面 / Underside Ra ≤ {_num(finish['ra_um'])} µm</p>
<p class="note">S235JR　·　E = 210 GPa　·　ρ = 7800 kg/m³　·　g = 9.80665 m/s²</p></div>
<div class="panel"><h2>{heading}　{_esc(row["id"])}</h2>
{checks}
<p class="note">{method}</p>
<p class="note">判定采用原始精度。 / Decisions use unrounded values.</p>
</div></section>"""


def _failed(checks):
    rows = []
    for check in checks:
        if not check["passed"]:
            value, limit = _pair(check)
            rows.append(f'{_metric(check["key"])}　{value} <span class="limit">({limit})</span>')
    return "<br>".join(rows)


def _log(result):
    reports = []
    for index, row in enumerate(result["attempts"], 1):
        ok = row["passed"]
        trial = f"{index:02d}"
        state = "PASS" if ok else "FAIL"
        detail = _failed(row["checks"])
        if row["warnings"]:
            warnings = {"short_beam": "梁偏短 / Short span",
                        "large_deflection": "挠度过大 / Large deflection",
                        "high_nominal_strain": "名义应变过高 / High nominal strain",
                        "compression_reaches_buckling": "轴压达到屈曲值 / Buckling load reached"}
            notes = [warnings.get(code, _esc(code)) for code in row["warnings"]]
            detail += "　警告 / Warnings　" + " · ".join(notes)
        feedback = []
        if row["excluded"]:
            feedback.append("反馈排除 / Excluded by feedback　" + ", ".join(map(_esc, row["excluded"])))
        if row["next"]:
            feedback.append("改选并复核 / Revise and recheck　" + _esc(row["next"]))
        if ok:
            feedback.append("保留全部硬约束，选用该方案。 / Accepted with all original limits.")
        changes = "".join(f"<p>{line}</p>" for line in feedback)
        reports.append(f"""<article class="trial{'' if ok else ' rejected'}" id="trial-{trial}">
<div class="trialtop">
<h3>{trial}　{_esc(row["id"])}　<b class="{'good' if ok else 'bad'}">{state}</b></h3>
<a href="studies/{trial}/report.html">有限元报告 / FEA {trial}</a></div>
{f'<p class="bad">{detail}</p>' if detail else ''}
{changes}</article>""")
    if result["stop"] == "BUDGET":
        left = ", ".join(map(_esc, result["remaining"]))
        reports.append(f'<p class="note">待复核 / Unchecked　{left}</p>')
    if not reports:
        return ""
    return f"""<section class="section" id="trials">
<h2>复核与纠错 <span>Verification and correction</span></h2>
<p>复核取长度上限 {_num(result["loads"]["worst_length_mm"])} mm，叠加横向力与载荷重力。</p>
<p class="note">Use the maximum length with both tip forces. Buckling is checked separately.</p>
{''.join(reports)}</section>"""


def _policy(spec, result):
    if result["mode"] == "course":
        return """<p>课设先满足功能，再优先减少工序。工序数相同时按截面积、编号排序。</p>
<p>After meeting the checks, minimize operations, then section area and ID.</p>"""
    rates = spec["prices"]
    lines = [
        "在满足要求的前提下按估算成本、工序数、截面积和编号排序。",
        "Rank feasible designs by estimated total cost, then operations, section area and ID.",
        f'公称长度毛坯 / Nominal-length blank　{_money(rates["stock_fen_per_kg"])}/kg',
        f'来源 / Source　{_esc(rates["source"])}　·　输入费率估算，未经询价。 / Input rates, no verified quote.',
    ]
    if rates["source"].upper().startswith("DEMO"):
        lines.append("本例使用演示费率。 / Illustrative rates only.")
    if result["recommended"]:
        item = next(c for c in result["candidates"] if c["id"] == result["recommended"])
        fields = (("stock_fen", "毛坯 / Stock"), ("cut_fen", "切断 / Cut"), ("trim_fen", "修宽 / Trim"),
                  ("finish_fen", "精整 / Finish"), ("total_fen", "总成本 / Total"))
        lines.append("　·　".join(f'{label} {_money(item["cost"][key])}' for key, label in fields))
    return "".join(f"<p>{line}</p>" for line in lines)


def _catalog(spec, result):
    engineering = result["mode"] == "engineering"
    columns = ["方案 / ID", "毛坯宽 / Blank mm", "工序 / Ops"]
    if engineering:
        columns.append("成本 / CNY")
    columns.append("判定 / Decision")
    head = "".join(f"<th>{col}</th>" for col in columns)
    excluded = {candidate["id"]: (i, candidate["checks"])
                for i, item in enumerate(result["attempts"], 1)
                for candidate in item["feedback"] if candidate["rejected"]}
    trials = {item["id"]: i for i, item in enumerate(result["attempts"], 1)}
    rows = []
    for item in result["candidates"]:
        key = item["id"]
        selected = key == result["recommended"]
        if key in trials:
            trial = f"{trials[key]:02d}"
            decision = "选用 / Selected" if selected else "复核失败 / Failed"
            label = f'<a href="#trial-{trial}">{decision} · {trial}</a>'
        elif key in excluded:
            index, checks = excluded[key]
            trial = f"{index:02d}"
            label = f'<a href="#trial-{trial}">反馈排除 / Excluded · {trial}</a><br>' + _failed(checks)
        elif item["reasons"]:
            label = '<span class="bad">初筛失败 / Screen failed</span><br>' + _failed(item["checks"])
        else:
            label = "未复核 / Not tested"
        values = [_esc(key), _esc(item["blank_width_mm"]), _esc(item["operations"])]
        if engineering:
            values.append(_money(item["cost"]["total_fen"]))
        values.append(label)
        cells = "".join(f'<td data-label="{k}"><span>{v}</span></td>'
                        for k, v in zip(columns, values, strict=True))
        rows.append(f'<tr class="{"choice" if selected else ""}">{cells}</tr>')
    return f"""<section class="section">
<h2>候选与取舍 <span>Candidate decisions</span></h2>
<p>初筛采用公称长度与载荷重力，复核失败后按超限项重新筛选。型号 B 表示成品宽 × 厚，单位 mm。</p>
<p class="note">Screen at nominal span under payload weight. Recheck failed criteria before retrying. B denotes width × thickness in mm.</p>
<div class="panel" id="catalog">
<table class="catalog"><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>
<div id="basis">{_policy(spec, result)}</div>
</div></section>"""


def render(spec, result) -> str:
    """Render canonical input and its agent result. No scripts or external assets."""
    verified = result["stop"] == "VERIFIED"
    if (verified != (result["status"] == "PASS") or verified != bool(result["recommended"])
            or verified != bool(result["attempts"] and result["attempts"][-1]["passed"])
            or verified and result["attempts"][-1]["id"] != result["recommended"]):
        raise ValueError("inconsistent agent decision")
    mode = {"course": "课程设计 / Course", "engineering": "工程应用 / Engineering",
            None: "用途待定 / Mode missing"}[result["mode"]]
    project = _esc(spec.get("drawing", "—")) + "　·　Rev " + _esc(spec.get("revision", "—"))
    drawing = links = ""
    if verified:
        links = _links([("drawing/base.svg", "加工图 / Drawing"), ("drawing/bom.csv", "明细 / BOM"), ("part.step", "实体 / STEP")])
        drawing = """<p>图纸 X/Y/Z 对应有限元 Z/X/Y。 / Drawing axes X/Y/Z map to FEA Z/X/Y.</p>"""
    if result["stop"] == "MISSING":
        missing = "　·　".join(_esc(k) for k in result["missing"])
        content = f'<section class="panel"><h2>待补字段 <span>Missing fields</span></h2><p>{missing}</p></section>'
    else:
        content = _basis(spec, result) + _log(result) + _catalog(spec, result)
    files = _links([("input.json", "输入 / Input"), ("results.json", "结果 / Results"),
                    ("trace.jsonl", "执行记录 / Trace"), ("manifest.json", "清单 / Manifest")])
    digest = b64encode(sha256(_STYLE.encode()).digest()).decode("ascii")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{digest}'; base-uri 'none'">
<title>{project} · 悬臂梁设计评审 / Cantilever design review</title>
<style>{_STYLE}</style></head>
<body><header><div class="mast"><strong>MECHRUNBOOK　/　DESIGN AGENT</strong>
<span>{project}　·　{mode}</span></div></header>
<main><div class="head"><h1>悬臂梁设计评审 <span lang="en">Cantilever design review</span></h1>
{links}</div>{_summary(spec, result)}{content}
<footer><div class="refs"><b>复核资料 / Evidence</b>{files}</div>
{drawing}
<p>适用范围为实心矩形等截面线弹性小挠度梁。夹持区局部应力、疲劳与制造能力须另行核实。</p>
<p>Linear, small-deflection solid beam. Clamp stress, fatigue and manufacturability remain open.</p>
<p>计算仅供评审，不作投产或安全放行。 / Review only. No production or safety approval.</p>
</footer></main></body></html>
"""

