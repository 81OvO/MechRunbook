# 承压桥板联改 / Guided ram and bored bridge

把模型和校核条件放在同一输入内。先看[尺寸](fixture.json)、[行程不足](short.json)、[配套工位](station.json)与[分析条件](settings.json)。所有数据均为合成示例。调用方保留原始摘要，在全新目录中生成文件。

```text
python -B -m mechrunbook bridge tools
python -B -m mechrunbook bridge build examples/bridge/fixture.json --out bench
python -B -m mechrunbook bridge verify bench --expect-sha256 MANIFEST_HASH
python -B -m mechrunbook bridge build examples/bridge/short.json
python -B -m mechrunbook bridge transfer examples/bridge/fixture.json --station examples/bridge/station.json --settings examples/bridge/settings.json --condition trip
```

1. 设计以 mm 为单位，钢材密度用 kg/m³。桥板中心孔、两个底座、环、压头和导架以同一原点和 Z 轴建立。零件图的下表面为基准 A。先看 section.svg 的剖面、明细序号和尺寸，再核对 bom.csv。工程图上的尺寸、表面与形位要求是名义设计假设，未标孔位置公差、紧固、热处理和检验工装，不能用于制造。未解析螺栓、实体压入量或设备安全。
2. 先确定修订后桥板和工件的标称高度，再加标称行程求固定上止点。初案仅换下方桥板，保持压头安装位置。可用空载行程减至初触的距离，再扣板厚、环高、安装三项最坏偏差，得到轴向余量。径向余量为直径间隙扣两项直径偏差后取半，再减径向跳动。空载末端导向啮合按导套长度减可用行程。平行度与平面度各自比较厚度总公差。
3. 本例初案、改厚后和增加空载行程三项最坏余量依次为 −6.3、−0.3、4.7 mm。总筛选只评价 proposed。前两项失败始终可见。实际装配只采用标称行程。追加量是方案预算，不能继续驱动压头穿入刚性工件。六个实例分成五项物料，计入检测环。
4. 工位的 source_sha256 应为 build 的 input_sha256，即完整模型和校核条件按规范 JSON 计算的摘要。变更任一尺寸应先重新生成图和清单，再检查工位几何、版次及来源。传载使用工装坐标，保留压力偏心，不把送料轴坐标直接套到支承。两侧等宽且齐边，支承跨距等于桥长减一块支承宽度。transfer 复算含导柱的[工位](../pressline/README.md)后，将正常工况或故障峰值作为等效静载。失败或缺测会阻断载荷导出，错误输入返回 2。校核返回 1 表示存在失败，3 表示仍需核验。力、力矩、疲劳、模态和实体结果还须单独审查。
5. 将返回的 solid 交给 [bolster](../bolster/README.md)。孔边强度和连接拉力分别判断。双向传力不证明存在可承受拉力的连接。

```python
from pathlib import Path
import json
from mechrunbook import bridge, bolster

def read(name):
    return json.loads(Path("examples/bridge", name + ".json").read_bytes())

x = bridge.transfer(read("fixture"), read("station"), read("settings"))
if x["solid"] is not None:
    study = bolster.solve(x["solid"])
    print(study["status"], study["levels"][-1]["values"])
```

## 原生记录 / Native observations

本组所有命令只离线运行。[受控原生示例](../sw/bridge/README.md)有独立授权条件。仅对已获准、可信、完整的 bridge-issue 记录执行 `bridge inspect INPUT --record RUN/lab/results.json --expect-sha256 RESULTS_HASH`。逐项查初版、原位、异目录的文件摘要、事件、关联尺寸、明细气泡、模型体积、配合与程序拖动。固定的原生文档密度和注记需与设计者输入另核。实测读取器按本例固定的 A 面平面度 0.03 mm、上表面平行度 0.04 mm、Ra 1.6 和旧式形位框对照。其他框编码保留待审。原生例整体未通过，后续双层固定状态检查只做了离线验证。记录一致也不能替代退出码、报警、PDF 目检、真人拖动或异机复验。合成例只演示软件计算。

## English

Run the commands above from the repository root. Keep the manifest digest from the first build separately. Verify regenerates the section, nominal BOM, input and result from the saved specification. The plate plan uses an underside datum. All dimensions are in mm, roughness in µm and density in kg/m³. Material and callouts are assumptions. No fabrication release is implied.

The ram home is fixed by the revised stack. Cases retain the initial blank, the edited plate and a proposed increase in available empty travel. The proposed case determines the design screen. Reserve deducts thickness, test ring height and installation deviations. Radial clearance deducts diameter tolerances and runout. Neither the extra travel nor rigid overclosure is exercised in CAD.

Pin the design's canonical input_sha256 in the station request. Transfer checks the revision, guide, supports, deck and actuator against the drawing, replays the station and produces a solver request only if its prerequisites are met. Use nominal or trip for the pressure history point. The fixture frame is independent of conveyor direction. The trip is a static sensitivity, with no transient proof. Check interface traction and converge the displacement, hole stress and frequencies. Missing or failed screens block transfer. A malformed or stale input returns 2, a failed screen returns 1 and an unverified study returns 3.

Inspect reads a pinned, intact result directory. The example has not passed overall native acceptance. The revised two-scope check is tested offline. The fixed A-face flatness note, upper parallelism and finish use 0.03 mm, 0.04 mm and Ra 1.6 respectively. Alternate tolerance frame encodings need review. The audit checks local references, solids, views, dimensions, BOM items and slider telemetry. It cannot authenticate the run or assess host shutdown. Review the native drawings visually and check the host separately. No client is started by this group.
