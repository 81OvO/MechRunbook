"""Standalone bilingual HTML, rendered from solved nodal values with no active content."""
from html import escape


_STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f7f7f2;color:#14343b;font:15px/1.6 system-ui,"Microsoft YaHei",sans-serif}
main,header>div{width:min(1120px,92%);margin:auto}
header{background:#133944;color:#fff;border-top:6px solid #eda948;padding:30px 0}
h1,h2,p{margin:0}h1{font-size:clamp(27px,4vw,39px);line-height:1.25;margin:12px 0}
h2{font-size:20px;margin-top:30px}h2 span{font-size:16px;color:#446368;font-weight:500}
small{font-size:13px}header small{letter-spacing:.1em;color:#a8ded1}
header p{color:#def0ec}header b{display:inline-block;color:#ffcf85}
nav{display:flex;gap:24px;flex-wrap:wrap;padding:15px 0}
a{color:#08675b;text-underline-offset:4px}strong,td{font-variant-numeric:tabular-nums}
.kpis,.plots{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:12px 0}
.kpis div,figure,.scroll{background:#fff;border:1px solid #d7e0de;border-radius:8px;min-width:0}
.kpis div{padding:16px;border-top:3px solid #128574}
strong{display:block;font-size:clamp(20px,2.2vw,28px);overflow-wrap:anywhere}
strong small{font-weight:500}.muted{color:#526b70}
.plots{grid-template-columns:repeat(2,1fr)}figure{margin:0;padding:14px 12px}
svg{display:block;width:100%;height:auto}
figcaption{padding:0 6px;font-weight:650}figcaption span{font-size:13px;color:#45696d;font-weight:500}
.labels{display:flex;gap:15px;flex-wrap:wrap;margin-left:8px;font-size:13px}
.labels b{border-bottom:3px solid;padding:0 4px}
.scroll{overflow-x:auto;margin:12px 0}table{border-collapse:collapse;width:100%;white-space:nowrap}
th,td{text-align:right;border-bottom:1px solid #e4ebe9;padding:9px 13px}
th:first-child,td:first-child{text-align:left}th{background:#ecf2f0;color:#36565c;font-size:13px}
tr:last-child td{border:0}.warn{border-left:5px solid #c2651a;background:#fff0dc;padding:12px;margin:10px 0}
footer{border-top:1px solid #bbcdca;margin:32px 0;padding:20px 0}
@media(max-width:850px){.kpis{grid-template-columns:repeat(2,1fr)}.plots{display:block}figure{margin:12px 0}}
@media(max-width:470px){.kpis div{padding:10px}.kpis small{font-size:12px}nav{gap:12px}}
@media print{body{font-size:10pt;background:white}header{background:white;color:#14343b}
header p,header b,header small{color:inherit}.scroll{overflow:visible}th,td{padding:3px;font-size:8pt}
nav{display:none}figure,tr,.kpis{break-inside:avoid}.plots{display:grid}h2{break-after:avoid}}
"""

_WARNINGS = {
    "short_beam": "长边比低于 10，需评估剪切影响。 / Slenderness below 10. Check shear effects.",
    "large_deflection": "挠度超过跨度的 5%，请复核几何非线性。 / Tip travel exceeds 5% of span. Check geometric nonlinearity.",
    "high_nominal_strain": "名义应变超过 1%，请复核材料适用性。 / Nominal strain exceeds 1%. Review the elastic model.",
    "compression_reaches_buckling": "参考轴压达到或超过首阶临界值。 / Reference compression reaches or exceeds first buckling.",
}


def _num(x):
    return f"{x:.7g}" if x else "0"


def _plot(title, subtitle, series, length):
    """All series are sampled at the same longitudinal stations."""
    peak = max(abs(value) for _, values in series for value in values)
    low = -peak if any(min(values) < 0 for _, values in series) else 0.0
    high = peak if any(max(values) > 0 for _, values in series) else 0.0

    def y(value):
        return 24 + 142*(high-value)/(high-low)

    lines = [f'<svg viewBox="0 0 500 200" role="img" aria-label="{escape(title)}">',
             '<g fill="#4c686e" font-size="13" text-anchor="end">']
    for value in (high, (high+low)/2, low):
        pos = y(value)
        lines.append(f'<path d="M 88 {pos} H 474" stroke="#d3dfdd"/>'
                     f'<text x="78" y="{pos+5}">{value:.4g}</text>')
    lines.append(f'<path d="M 88 24 V 166 M 88 {y(0)} H 474" fill="none" stroke="#839b98"/>'
                 f'<text x="92" y="189">0</text><text x="280" y="189" text-anchor="middle">Z · mm</text>'
                 f'<text x="474" y="189">{_num(length)}</text></g>')
    labels = []
    for (name, values), color, dash in zip(series, ("#00766a", "#b64c19", "#54489b"), ("none", "8 4", "3 3")):
        points = " ".join(f"{88+386*i/(len(values)-1):.3f},{y(value):.3f}" for i, value in enumerate(values))
        lines.append(f'<polyline stroke="{color}" stroke-dasharray="{dash}" stroke-width="2.8" '
                     f'fill="none" points="{points}"><title>{name}</title></polyline>')
        labels.append(f'<b style="border-color:{color}">{name}</b>')
    return (f'<figure><figcaption>{title} <span>{subtitle}</span></figcaption>'
            f'{"".join(lines)}</svg><div class="labels">{"".join(labels)}</div></figure>')


def _table(columns, rows):
    heads = "".join(f'<th scope="col">{name}</th>' for name in columns)
    body = "".join("<tr>" + "".join(f"<td>{value}</td>" for value in row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><thead><tr>{heads}</tr></thead><tbody>{body}</tbody></table></div>'


def render(spec, result):
    """Return UTF-8 ready markup for a validated, solved study."""
    m, f, s = spec["material"], spec["tip_force_N"], result["summary"]
    length, nodes = spec["length_mm"], result["nodes"]
    kpis = [
        ("端部挠度 · Tip travel", "deflection_mm", "mm"),
        ("根部弯应力 · Root |σ|", "max_abs_stress_MPa", "MPa"),
        ("基频 · First bending", "frequency_Hz", "Hz"),
        ("临界轴压 · First buckling", "critical_load_N", "N"),
    ]
    panels = "".join(f"<div><small>{label}</small><strong>{_num(s[key])} <small>{unit}</small></strong></div>"
                     for label, key, unit in kpis)
    warnings = "".join(f'<p class="warn">{_WARNINGS[tag]}</p>' for tag in result["warnings"])
    if result["status"] != "SOLVED":
        warnings += '<p class="warn">数值校验失败。 / Numerical checks failed.</p>'
    motion = _plot("横向位移", "Displacement · mm",
                   [(a.upper(), [row[f"u{a}_mm"] for row in nodes]) for a in ("x", "y")], length)
    stress = _plot("截面最大弯应力", "Peak bending stress · MPa",
                   [("max |σz|", [row["max_abs_stress_MPa"] for row in nodes])], length)
    shapes = []
    for group, name, caption in (("modal", "自由振型", "Vibration"), ("buckling", "失稳形态", "Buckling")):
        series = [(f"{r['order']} 阶 · Mode {r['order']}", r["shape"])
                  for r in result[group] if r["axis"] == "x"]
        shapes.append(_plot(name, caption, series, length))
    by_axis = {(r["axis"], r["order"]): r for r in result["buckling"]}
    rows = []
    for modal in result["modal"]:
        key = modal["axis"], modal["order"]
        buckling = by_axis[key]
        rows.append((key[0].upper(), key[1], _num(modal["frequency_Hz"]),
                     _num(buckling["critical_load_N"]), _num(buckling["factor"])))
    spectrum = _table(("位移 / Axis", "阶次 / Order", "频率 / Hz", "临界载荷 / N", "系数 / Factor"), rows)
    accuracy = _table(("指标 / Metric", f"{result['coarse_elements']} 单元", f"{result['elements']} 单元",
                       "解析 / Exact", "相对误差 / Error", "容限 / Limit", "判定"),
                      ((c["metric"], _num(c["coarse"]), _num(c["fine"]), _num(c["reference"]),
                        f"{c['relative_error']:.3g}", f"{c['limit']:.3g}", "OK" if c["passed"] else "FAIL")
                       for c in result["convergence"]))
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>矩形悬臂梁 · Cantilever study</title><style>{_STYLE}</style></head>
<body><header><div><small>MECHRUNBOOK　/　FEA　·　EULER–BERNOULLI</small>
<h1>矩形悬臂梁 <span lang="en">Cantilever study</span></h1>
<p>X × Y × Z　{_num(spec['width_x_mm'])} × {_num(spec['height_y_mm'])} × {_num(length)} mm　
·　{_num(s['mass_kg'])} kg　·　Z = 0 固支 / Fixed　·　<b>{result['status']}</b></p>
</div></header><main>
<nav><a href="#static">静力 Static</a><a href="#modes">模态与屈曲 Modes</a><a href="#checks">校验 Checks</a>
<a href="input.json">输入 Input</a><a href="results.json">结果 Results</a></nav>
<div class="kpis">{panels}</div>{warnings}
<p>E = {_num(m['E_MPa'])} MPa　·　ρ = {_num(m['density_kg_m3'])} kg/m³　·　ν = {_num(m['nu'])}
（记录值 / metadata）</p>
<p class="muted">独立线性梁模型。数值校验不代表工程放行。 / Independent linear beam model. Numerical checks only.</p>
<section id="static"><h2>01　端部横向载荷 <span>Tip loading</span></h2>
<p>F = ({_num(f['x'])}, {_num(f['y'])}, 0) N　·　端部 / Tip (X, Y) = ({_num(s['tip_x_mm'])}, {_num(s['tip_y_mm'])}) mm</p>
<div class="plots">{motion}{stress}</div>
<p class="muted">根部取名义弯曲正应力，忽略夹持区局部应力集中。 / Nominal bending stress excludes local clamp effects.
<a href="nodes.csv">节点 / Nodes CSV</a></p></section>
<section id="modes"><h2>02　自由振动与线性屈曲 <span>Free vibration &amp; buckling</span></h2>
<p>独立工况，空载模态与 −Z 参考轴压 {_num(spec['compression_N'])} N。首阶系数 {_num(s['buckling_factor'])}。</p>
<p class="muted">Separate cases. Unloaded modes and compressive thrust along −Z. Factor = critical load / reference load.</p>
<div class="plots">{''.join(shapes)}</div>
<p>两向归一化形状相同，幅值无量纲。阶次按位移方向分别计数。 / X and Y share normalized shapes. Order within each bending plane.</p>
{spectrum}<a href="modes.csv">全阶节点 / Mode shapes CSV</a></section>
<section id="checks"><h2>03　网格加密与解析对照 <span>Mesh refinement &amp; theory</span></h2>
<p>最大相对残差 / Peak relative residual　{result['max_relative_residual']:.3g}　
·　容限 / Limit　{result['residual_limit']:.3g}</p>
{accuracy}<a href="convergence.csv">数值校验 / Convergence CSV</a></section>
<footer>仅考虑小挠度、等截面梁的双向弯曲。未检查剪切变形、扭转、屈服或非线性失稳。<br>
Small-deflection bending of a uniform beam. Shear flexibility, torsion, yielding and nonlinear collapse are outside scope.</footer>
</main></body></html>
"""
