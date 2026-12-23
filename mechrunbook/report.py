"""Standalone reports, with local links and inline SVG only."""

from html import escape


_NAMES = {
    "crank": "曲柄", "rod": "连杆", "bias": "注入偏差", "tolerance": "容差",
    "ground": "机架", "coupler": "连杆", "rocker": "摇杆",
    "min_angle": "下限", "max_angle": "上限",
}
_SYMBOLS = {"deg": "°", "mm": " mm"}
_CSS = """
*{box-sizing:border-box}
:root{font:15px/1.55 "Segoe UI","Microsoft YaHei",sans-serif;color:#162e42;
background:#eff3f6;font-variant-numeric:tabular-nums}
body,h1,h2,p{margin:0}
header{background:#112d40;color:#fff}
main,.bar,footer{max-width:1340px;margin:auto;padding:0 3%}
.bar,.head,.meta,.legend{display:flex;align-items:center;justify-content:space-between;gap:12px}
.bar{padding-top:28px;padding-bottom:28px;flex-wrap:wrap}
.brand{color:#97d6da;font-weight:700;letter-spacing:.12em;font-size:13px}
h1{font-size:clamp(25px,3vw,34px);letter-spacing:.02em;line-height:1.3;margin-top:8px}
.tally{display:flex;gap:28px;line-height:1.25;color:#c8dae7;font-size:14px}
.tally b{display:block;color:#fff;font-size:32px}
.tally .ok b{color:#87e4bf}
.tally .ng b{color:#ffc4aa}
.meta{flex-wrap:wrap;margin:19px 0;color:#455d70}
a{color:#0c5993;text-underline-offset:3px}
nav{display:flex;gap:18px}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px}
article{background:white;border:1px solid #dae3eb;border-radius:10px;padding:22px;min-width:0}
h2{font-size:21px}
.id{font:13px/1.4 Consolas,monospace;color:#526a7e;overflow-wrap:anywhere}
.tag{font-weight:700;white-space:nowrap;font-size:14px;background:#d9f4ea;
color:#116145;padding:4px 11px;border-radius:5px}
.tag.FAIL{background:#ffe6da;color:#a33213}
.params{display:flex;flex-wrap:wrap;gap:3px 16px;margin:14px 0;
border-top:1px solid #e1e9ef;padding-top:12px;color:#405a70;font-size:14px}
table{width:100%;border-collapse:collapse;font-size:14px}
th,td{text-align:right;padding:7px 4px;border-bottom:1px solid #dee6ed;white-space:nowrap}
th{background:#f0f4f7;color:#486278;font-size:13px}
td:first-child,th:first-child{text-align:left}
td.PASS{color:#086849;font-weight:700}
td.FAIL{color:#b73211;font-weight:700}
.scroll{overflow:auto}
.legend{margin:18px 0 0;flex-wrap:wrap;font-size:14px;color:#315776}
.legend span{font-size:13px;color:#995624}
svg{width:100%;display:block;max-height:228px;overflow:visible}
svg text{font:13px "Segoe UI",sans-serif;fill:#526a7e}
.note,footer{font-size:14px;color:#526779}
.note{margin-top:10px}
.link{margin-top:12px;font-size:14px}
footer{padding-top:22px;padding-bottom:30px;overflow-wrap:anywhere}
@media(max-width:1000px){.grid{grid-template-columns:1fr}}
@media(max-width:560px){article{padding:14px}.tally b{font-size:25px}.bar{padding:18px 4%}
td,th{font-size:12px;padding:7px 3px}.grid{gap:14px}.legend{font-size:13px}}
@media print{body{background:white}header{print-color-adjust:exact}
.grid{display:block}article{break-inside:avoid;margin-bottom:14px}nav,.link{display:none}}
"""


def _chart(case, curve):
    values = curve[case["plot_key"]]
    limits = [check["limit"] for check in case["checks"]]
    lo, hi = min(min(values), min(limits)), max(max(values), max(limits))
    # Scale before subtracting or multiplying, even for values near float limits.
    scale = max(abs(hi), abs(lo)) or 1.0
    lower, upper = lo / scale, hi / scale
    span = upper - lower

    def y(value):
        ratio = ((value / scale - lower) / span) if span else 0.5
        return 149 - 115 * ratio

    title = escape(case["plot_label"])
    parts = [
        f'<div class="legend"><b>{title}</b><span>虚线为限值</span></div>',
        f'<svg role="img" aria-label="{title}随曲柄相位变化" viewBox="0 0 540 197">',
    ]
    for q in (0, 90, 180, 270, 360):
        x = 80 + 440 * q / 360
        parts.append(f'<path d="M{x} 14V166" stroke="#e3eaf0"/>'
                     f'<text x="{x}" y="186" text-anchor="middle">{q}°</text>')
    for v in ([lo, lo / 2 + hi / 2, hi] if hi != lo else [lo]):
        pos = y(v)
        value = "0" if abs(v / scale) < span * 1e-8 else f"{v:.4g}"
        parts.append(f'<path d="M80 {pos:.2f}H520" stroke="#e3eaf0"/>'
                     f'<text x="72" y="{pos+4:.2f}" text-anchor="end">{value}</text>')
    points = " ".join(f"{80+440*q/360:.2f},{y(v):.2f}"
                      for q, v in zip(curve["phase_deg"], values, strict=True))
    parts.append(f'<polyline points="{points}" fill="none" stroke="#096baa" '
                 'stroke-width="2.6" stroke-linejoin="round"/>')
    for v in limits:
        parts.append(f'<path d="M80 {y(v):.2f}H520" stroke="#b95715" '
                     'stroke-width="1.8" stroke-dasharray="6 5"/>')
    return "".join(parts) + "</svg>"


def _status(code):
    return "通过" if code == "PASS" else "越界"


def _check(check):
    unit = escape(_SYMBOLS.get(check["unit"], " " + check["unit"]))
    status = check["status"]
    op = "≤" if check["operator"] == "<=" else "≥"
    actual, limit = check["actual"], check["limit"]
    a, b = f"{actual:.9g}", f"{limit:.9g}"
    if a == b and actual != limit:
        a, b = repr(actual), repr(limit)
    return (f'<tr><td>{escape(check["label"])}</td><td>{a}{unit}</td>'
            f'<td>{op} {b}{unit}</td><td>{check["phase_deg"]:.3f}°</td>'
            f'<td class="{status}">{_status(status)}</td></tr>')


def _card(case, curve):
    params = "".join(
        f'<span>{escape(_NAMES.get(key, key))} <b>{val:.9g}'
        f'{escape(_SYMBOLS.get(unit, " " + unit))}</b></span>'
        for key, (val, unit) in case["normalized"].items()
    )
    checks = "".join(_check(c) for c in case["checks"])
    status = case["status"]
    return f"""
    <article>
      <div class="head"><div><h2>{escape(case["title"])}</h2>
        <div class="id">{escape(case["id"])}</div></div>
        <span class="tag {status}">{_status(status)} · {status}</span></div>
      <div class="params">{params}</div>
      <div class="scroll"><table><thead><tr><th>校核项</th><th>计算值</th>
        <th>判据</th><th>曲柄相位</th><th>结果</th></tr></thead>
        <tbody>{checks}</tbody></table></div>
      {_chart(case, curve)}
      <p class="note">{escape(case["method"])}</p>
      <p class="link"><a href="{case["csv"]}">曲线 CSV · {case["points"]} 点</a></p>
    </article>"""


def render(report, curves):
    cards = "".join(_card(c, d) for c, d in zip(report["cases"], curves, strict=True))
    conclusion = "存在越界工况" if report["failed"] else "全部工况通过"
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>MechRunbook · {conclusion}</title><style>{_CSS}</style></head><body>
<header><div class="bar"><div>
  <div class="brand">MechRunbook &nbsp; / &nbsp; {report["version"]}</div>
  <h1>机构校核 · {conclusion}</h1></div>
  <div class="tally">
    <div><b>{len(curves)}</b>工况</div>
    <div class="ok"><b>{report["passed"]}</b>通过</div>
    <div class="ng"><b>{report["failed"]}</b>越界</div>
  </div></div></header>
<main><div class="meta">
  <span>离线计算 · 曲柄相位 0° 至 360° · 各项均须通过</span>
  <nav><a href="input.json">输入参数</a><a href="report.json">完整结果 JSON</a></nav>
</div><div class="grid">{cards}</div></main>
<footer>判定使用未舍入数值。结论仅覆盖所列运动学判据，未验证强度、干涉或样机性能。
<br>规范化 JSON 输入 SHA-256 &nbsp; {report["input_sha256"]}</footer>
</body></html>
"""
