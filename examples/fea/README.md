# 矩形悬臂梁有限元 · Cantilever finite elements

在项目根目录用 Python 3.12 标准库调用。每次导出都选一个全新目录。三项分析相互独立，共用同一截面和网格。

Run from the repository root with Python 3.12. The solver uses only the standard library. Choose a fresh output directory. The three studies share a section and mesh but use separate loads.

~~~sh
python -B -m mechrunbook fea tools
python -B -m mechrunbook fea solve examples/fea/cantilever.json --out beam-study
python -B -m mechrunbook fea verify beam-study
~~~

打开 `beam-study/report.html` 查看曲线和校验表。省略 `--out` 可直接从标准输出获得完整 JSON。输入文件可用 `-` 代替，表示从标准输入读取。使用 PowerShell 5.1 启动器时可用 `--stdin`。

Open `beam-study/report.html` for plots and numerical checks. Omit `--out` to return the full solution as JSON. Use `-` to read JSON from stdin, or `--stdin` with the Windows PowerShell 5.1 launcher.

~~~python
import json
from pathlib import Path
from mechrunbook.fea import solve

spec = json.loads(Path("examples/fea/cantilever.json").read_bytes())
result = solve(spec)
print(result["status"], result["warnings"], result["summary"])
print(result["modal"][0]["axis"], result["modal"][0]["shape"])
~~~

## 示例与结果 · Example and results

[公开输入](cantilever.json)采用示例材料及边界。直梁沿 +Z，从 Z = 0 固支到 Z = 300 mm 自由端。截面按 X × Y 取 20 × 10 mm。E = 210000 MPa，ρ = 7800 kg/m³，ν = 0.3。粗网格 8 个单元，细网格 16 个。

The [example](cantilever.json) uses illustrative properties and loading. The beam extends from a fixed root at Z = 0 to a free end at +300 mm, with 20 mm along X and 10 mm along Y. The coarse and fine meshes use 8 and 16 elements.

| 计算 / Study | 载荷 / Loading | 细网格结果 / Fine mesh |
| --- | --- | --- |
| 线性静力 / Static | 末端 / Tip (0, −100, 0) N | 端部 / Tip Y −2.57143 mm · 根部 / Root ±90 MPa |
| 自由振动 / Free vibration | 无预载 / Unloaded | 最低弯曲频率 / First bending 93.1323 Hz · Y |
| 线性屈曲 / Buckling | 末端 / Tip (0, 0, −1000) N | 首阶 / First 9595.45 N · Y · 系数 / Factor 9.59545 |

Y 向挠曲绕 X 轴，本例是弱轴弯曲。频率和屈曲均输出每个弯曲方向的前三阶。形态沿 Z 采样，最大节点幅值归一为 1，端部为正。屈曲系数是临界载荷除以参考轴压。评价安全性还需另查材料强度、初始缺陷、连接和规范。

Y motion bends about X, the weak axis here. The solver reports three modes per bending plane for each eigenproblem. Shapes are sampled along Z with unit peak absolute nodal translation and positive tip. The factor divides critical load by reference compression. Assess material strength, imperfections, joints and applicable design codes separately.

## 文件与退出码 · Files and exit codes

| 文件 / File | 内容 / Contents |
| --- | --- |
| `input.json` | 规范化输入 / Canonical input |
| `results.json` | 截面、摘要、节点、形态、收敛与告警 / Section, summary, nodes, shapes, checks and warnings |
| `nodes.csv` | 细网格位移、斜率与四角应力 / Fine mesh translations, slopes and corner stresses |
| `modes.csv` | 每向每阶的节点幅值与特征量 / Nodal shapes and eigenresults for each plane and order |
| `convergence.csv` | 粗细网格、解析参考、相对差与容限 / Mesh pair, theory, relative differences and limits |
| `report.html` | 本地静态图表与校验表 / Standalone plots and checks |
| `manifest.json` | 求解器标识与前六件 SHA-256 / Solver identifier and six file hashes |

`verify` 从保存的输入重新求解，按字节比对七件文件，并拒绝增件、缺件、链接或篡改。保留原始命令回执中的 `manifest_sha256` 可额外辨别整套文件被替换。建议使用相同代码和 Python 环境复算，浮点末位或格式变化也会触发差异。

`verify` recomputes from the saved input and compares all seven files byte for byte. It rejects extra, missing, linked or changed files. Keep the original `manifest_sha256` separately to detect wholesale replacement. Use the same code and runtime for replay. Even last-bit or formatting changes matter.

- `0` · `SOLVED` 表示数值校验通过，请同时检查 `warnings`。工具发现返回 `OK`。 / Numerical checks passed. Read warnings separately. Discovery returns `OK`.
- `1` · `FAIL` 表示计算完成但数值校验未过。 / Completed with failed numerical checks.
- `2` · `ERROR` 表示输入、计算、文件或复算一致性错误。 / Invalid input, computation failure, file error or replay mismatch.

这是独立的一维梁有限元模型。不会加载 CAD、调用外部仿真或核实许可。请先读[方法、输入范围与适用边界](METHOD.md)。

This independent 1D beam model runs without CAD, external simulation or license checks. See [method, accepted ranges and limitations](METHOD.md).

[可选实体算例及退出风险 / Optional solid benchmark and shutdown risk](../sw/simulation/README.md)
