# 受限摆臂与换件复核 · Limited rotary joint and replacement

## 离线入口 · Offline entry points

从源码根目录使用 Python 3.12+。以下命令只读本地输入，均不会启动 CAD。Run from the source root with Python 3.12+. The following commands never start CAD.

~~~sh
python -B -m mechrunbook tools
python -B -m mechrunbook rotary tools
python -B -m mechrunbook rotary review examples/rotary/rotary.json
python -B -m mechrunbook rotary review examples/rotary/travel.json
python -B -m mechrunbook rotary review examples/rotary/overrun.json
~~~

~~~python
from pathlib import Path
import json
from mechrunbook.rotary import plan, review

spec = json.loads(Path("examples/rotary/rotary.json").read_bytes())
print(plan(spec)["span_mm"])
sample = json.loads(Path("examples/rotary/travel.json").read_bytes())
print(review(sample)["trials"])
~~~

| 输入 · Input | 预期 · Expected | 说明 · Meaning |
|---|---|---|
| [rotary](rotary.json) | PREPARED / 0 | 计算两止挡与限距，约 132.2611 至 231.3738 mm。Analytic design intent only. |
| [travel](travel.json) | PASS / 0 | 合成的正反向、超程指令、松开、重建和返回。Synthetic motion checks only. |
| [overrun](overrun.json) | FAIL / 1 | 正端过推时臂实际越限 1°。A pose crosses the positive stop by one degree. |
| 受控记录 · Controlled run | UNVERIFIED / 3 或 FAIL / 1 | 按下文核对功能、收据和宿主。Inspect function, receipt and host separately. |

输入错误退出 2。可用 `--expect-sha256 HEX` 锁定原始输入字节。CLI 的 `request_sha256` 对应原文件，`input_sha256` 为规范 JSON 摘要。Inputs and execution errors exit 2. Pin original request bytes with `--expect-sha256 HEX`. Compare file bytes with `request_sha256` and canonical JSON with `input_sha256`.

## 设计输入与复核

指定整数 `schema=1` 和可追溯的 `revision`，只用英文字母开头的字母、数字、下划线及连字符，最多 40 字符。世界坐标系为支座底面，转轴穿过原点并沿 +Z。角度按右手方向，零位沿 +X。单位 mm 和 deg。参数范围如下。

| 字段 · Field | 约束 · Range | 用途 · Role |
|---|---|---|
| `width_mm` | 16 ≤ W ≤ 80 | 臂宽 · lever width |
| `radius_mm` | 4W ≤ R ≤ 8W | 轴心到末孔中心 · centre distance |
| `thickness_mm` | 3 ≤ T ≤ 0.6W | 板厚 · plate gauge |
| `initial_bore_mm` · `replacement_bore_mm` | 2 至 0.6W | 换前与换后末孔直径，可相同 · initial and replacement outlet diameters, optionally equal |
| `half_angle_deg` | 15 ≤ β ≤ 55 | 对称工作角 ±β · symmetric travel |
| `saved_deg` | 3 ≤ abs(q) ≤ β − 5 | 非零保存角 · nonzero issue pose |

1. 支座厚 W/4，转轴半径 0.18W，臂孔留 0.1 mm 径向间隙。臂板局部 X 从 −W/2 至 R+W/2，Y 为 ±W/2。两根实体止挡柱半径 0.1W，柱心为 (0.55R, ±0.6W) 分别旋转 ±β 后的位置。到限时长侧面与相应止挡柱名义相切。按两外角点的距离单调分支换算原生限距，结果在 `span_mm`。实际机构仍需校核间隙、冲击、强度与装配公差。
2. 真实宿主中建立拉伸、凸台、贯穿切除、圆柱和止挡。用全局变量 `MR_Gauge` 驱动两版臂板的拉伸厚度。各试加 0.5 mm 再还原，回读实际尺寸、体积、特征身份和方程状态。其余轮廓由参数创建，草图未全部尺寸约束。
3. 固定支座，铰接轴孔保持可转，端面贴合，顶点高级限距约束工作角。先存档 A 件及原装配。核对旧件、实测几何和三条配合的实际引用，再仅在新副本中移除三条依赖和旧实例，重新选取 B 件的几何实体并重建依赖。同几何换件也必须重新识别。该方法限本工具生成的两件装配。
4. 检查非零位、原目录和另一新目录内的文件摘要、同级引用、配合及实体。每轮在只读副本中用 `IDragOperator` 依次正向到限、继续过推 6°、松开和重建、反向返回保存角，再做负端及返回。每步至多 3°，保留原始布尔响应和两件矩阵。比较命令与读回角，核对端点和状态漂移，检查多个静态位置的实体干涉。重新定位自由体的变换只发生在配合前的首次装入。
5. 判断 `functional_status`、`host_status`、`exit_status`、`warnings` 与 `strict_receipt`。原始工作进程和监督进程的退出、双路进程身份、Job 清空、事件、模板、设置、文件和收据单独审查。原生监督层即使结束正常也保留 UNVERIFIED/3。操作或宿主失败时保留 FAIL，缺原始记录不得推断通过。程序 API 拖动、程序视口消息和真人手拖分别取证，合成数据永不升级为原生实录。

### 静态配合与活动性

支座必须固定并回报约束码 3。摆臂必须未固定，保留静态码 2 或 3。活动性由只读重开后的实测轨迹证明。换件前先在原装配完成全套测量，换件存盘重开、移位重开各重复一次。首次生成共核 12 段运动和 15 次静态干涉，单独复开核 8 段与 10 次。各段回查三条配合和锁转状态。逐帧记录实例 ID、固定标记、矩阵、两侧止挡间隙与限距，独立按读回角和设计尺寸重算。两端分别过推 0.4°、3° 和 6°，对应侧止挡应接触。两条方程值按毫米模板与板厚逐项比对，系统尺寸从米换为毫米。原始实例、配合实体、限距和运动事件须与结果按顺序吻合。静态码、部分动作或缺少诊断的旧记录都不足以通过新版功能核验。

## English method and scope

Use integer schema 1 and a revision of up to 40 ASCII letters, digits, underscores and hyphens starting with a letter. The support base is the local world frame. +Z runs through the pivot, zero points along +X, angles use the right-hand rule. See the table for millimetres and degrees. The lever spans X from −W/2 to R+W/2, Y from −W/2 to W/2. The support is W/4 thick. A pin of radius 0.18W has 0.1 mm radial clearance. Rotate the two centres (0.55R, ±0.6W) by ±β. Lugs of radius 0.1W touch the appropriate long edge at each travel limit. On this range the anchor-to-corner distance is monotone, so its extrema define a native advanced distance mate.

The controlled adapter creates editable extrusions, bosses, through cuts and physical stops. A global variable `MR_Gauge` drives each plate's extrusion. Change it by +0.5 mm, restore it and compare feature identity, dimensions, volumes and equations after rebuilding and reopening. Sketches are parameter-generated and only partly dimensioned. Check the fixed base, free concentric rotation, coincident seat and travel limits against actual reference entities. Archive the first issue, invalidate only the three recognized dependencies, exchange the occurrence and reconstruct the mates from new geometry. The adapter accepts its own two-component family only.

The support must be fixed with static constraint code 3. The lever must be unfixed and retain code 2 or 3. Establish mobility through complete read-only drag trials on the original assembly before replacement, the saved replacement and its relocated copy. An issue requires 12 motion segments and 15 static interference checks. A separate reopening requires eight segments and ten checks. Apply increments up to 3° to each stop, overpush by 0.4°, 3° and 6°, release, rebuild and return. Each sample retains the reply, occurrence IDs, grounding, matrices, both stop gaps and travel span. Independently reconstruct each gap from the measured angle, verify contact on the correct side and check the post-drag mate set. Both equation values in the millimetre templates must match the measured gauge after converting the system dimension from metres. Reconcile the ordered component, mate reference, limit and sample events with the final report. Incomplete older traces cannot establish mobility. This exercise uses `IDragOperator`. Programmed viewport input, human dragging, a different machine, continuous collision clearance, stop loading and physical manufacture require separate evidence.

Read `functional_status`, `host_status`, `exit_status`, warnings and `strict_receipt` independently. Audit worker and supervisor identity and exit, job drainage, events, templates, settings, input and output hashes, operation trace and receipt. A coherent local component still retains the supervisor's UNVERIFIED/3. Do not turn missing records or host failures into success.

## 本机受控操作 · Supervised local run

仅供已授权的操作员在隔离环境单步执行。先按 [advanced](../sw/advanced/README.md) 核准本机、非提权专用会话、互斥、空白模板、安装与输入，使用同一版构建器完成隔离演练。有其他 CAD 实例、异常事件或身份不明时停止。不得接管现有实例。命令中的变量由受控环境提供，路径使用已核实的绝对本地路径，输出必须全新。不要组合成自动重试脚本。

Only an authorized operator should run the following stages, one at a time, with the [advanced](../sw/advanced/README.md) isolation procedure. Confirm an unelevated, exclusive session, trusted blank templates, verified installation and a successful rehearsal with the same executable. Stop on an existing CAD session, incident, identity conflict or failed step. Use verified absolute local paths, a fresh destination, no unattended batch or retry.

先把已审核的 `rotary.json` 单独放进新输入目录。在目录外建立输入清单，独立复核并保留其摘要。Stage only the reviewed `rotary.json`. Write the manifest outside the source folder and independently check its digest.

~~~powershell
python -B examples/sw/rotary/package.py rotary-issue $inputDir $index
~~~

按前述授权及隔离规则执行单轮。The following invocation starts a new controlled host and performs a single issue, replacement and relocation operation.

~~~powershell
python -B examples/sw/advanced/run.py --controlled-local --tool $tool --app $app --part $part --assembly $assembly --drawing $drawing --axis rotary-issue --change-set $inputDir --manifest $index --expect-sha256 $approvedIndexHash --out $run
~~~

关闭与事后监测完成后，保留整个 `$run`。独立核查原始数据，再离线重算。After shutdown and monitoring, retain the entire run. Review the raw evidence and then recompute offline.

~~~powershell
python -B -m mechrunbook rotary review (Join-Path $inputDir 'rotary.json') --package $run --expect-sha256 $approvedDesignHash
~~~

`lab/prior` 为换前件、基座和原装配。`lab/models` 为换件后的三个同级文件，`lab/relocated` 为重新打开的副本。另有授权且确需独立复开时，将已审核的 `lab/models` 三件和同版 `rotary.json` 放入另一全新目录，改用 `rotary-reopen` 独立建清单并按相同流程只读复查。不得把失败运行转成新输入以绕开失败。

Keep the previous assembly in `lab/prior`, the three final siblings in `lab/models` and the checked copy in `lab/relocated`. If separately authorized and needed, stage the three reviewed final files with the same design JSON in a fresh folder. Use `rotary-reopen` for both the manifest and the supervised read-only operation. A failed run cannot supply accepted upstream inputs.

