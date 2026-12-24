# 扫描、螺旋切除、异形放样和曲面

[参数样例](nominal.json)定义四个独立的可编辑零件。默认以相同的三处截面对照有端盖的放样实体和无端盖的放样曲面。截面偏心后仍逐条检查七个角点的对应关系。模型采用毫米，角度以度数说明。先从源码根目录离线检查。

~~~powershell
python -I -B examples/sw/forms/package.py plan examples/sw/forms/nominal.json
python -I -B examples/sw/forms/test_forms.py -v
~~~

| 参数 | 范围，含两端 | 含义 |
|---|---|---|
| bend_in / bend_out | 25–65 / 20–55 | XY 平面内沿 +X、+Y 的两直段长度 |
| bend_radius / bend_diameter | 14–32 / 6–14 | 相切四分之一圆的中心线半径、实心圆截面直径 |
| thread_diameter / thread_pitch | 16–26 / 2–4 | 圆柱外径和单头螺距 P，毛坯长 8P |
| loft_length / skin_length | 65–130 | 各自沿 Z 的长度 L |
| loft_offset / skin_offset | 5–18 | 各自出口沿 X 的偏移 E |

十项均须为数值，步进 0.1 mm。缺项、额外键、重复键、非有限数、越界和错误步进在启动宿主前拒绝。通过预检只表示符合输入域，不能保证每组几何都能由目标版本生成。实际建模还要通过实体检查、尺寸回读、试改、复原和重建。错误现场保留在新目录，禁止从中继续出图。

## 几何与复算

- Bend 用圆形轮廓沿两直段和中间相切圆弧扫描。体积等于截面积乘以两直段与四分之一圆弧的总长。原生编辑试验修改扫描截面直径 1 mm 后恢复。
- Thread 用等距十圈螺旋线引导圆形扫切，前后各越程一圈。刀径 0.8P，理论根径为外径减刀径。在 31° 和 121° 两方位测量实体槽口位置，从相邻槽距求螺距，从两方位的轴向相位差求旋向。在槽底另测根径。用理想圆刀积分复核切除量，允许相对差 0.2%。试改螺距 0.1 mm 时固定毛坯和刀径，随后恢复。此处是非标准圆弧牙底几何，不代表公制螺纹规格或配合检具。
- Loft 和 Skin 的三层七边形坐标如下。入口 Z 为 0，中间 Z 为 L/2，出口 Z 为 L。试改出口距离到 1.1L 时，中层保持原位置。独立检查曲面边界的 14 条自由边以及实体的两个端盖。示例草图未完全尺寸约束，修改输入文件后用新目录重新构建。
- 关联 A3 图包含四个模型视图。文字是生成时的输入值。更改模型后需重新出图核验。公差、材料、承载和可制造性不在示例范围内。

| 截面 | 局部顶点 (x,y)，依次连线并闭合 | 加到各点的平移 |
|---|---|---|
| 入口 | (−32,−18) (20,−18) (32,−6) (32,10) (15,22) (−19,22) (−32,8) | (0,0) |
| 腰部 | (−24,−13) (16,−13) (23,−7) (27,8) (16,16) (−14,18) (−24,6) | (E/4,2) |
| 出口 | (−16,−10) (10,−10) (17,−3) (17,6) (8,12) (−10,12) (−16,5) | (E,5) |

## 受控原生入口

按[受控示例](../advanced/README.md)准备授权的独立本机环境、程序、互操作程序集、空白模板和中文第一角法 A3 图框，编译 ExampleLab.exe 并先通过隔离演练。所有路径使用完整本机路径。每阶段独立运行，不连接其他会话。以可信输入新建目录。清单放在输入目录以外，核对清单逐件来源与摘要后单独提供其 SHA-256。清单本身不保证来源可信。

| $mode | $source 中的全部文件 | $out/lab/models |
|---|---|---|
| form-build | 将参数副本命名为 dimensions.json | 参数及 Bend、Thread、Loft、Skin 四个 SLDPRT |
| form-draw | 上一步完整输出的独立副本 | 另加 Forms.SLDDRW、Forms.pdf |
| form-verify | 出图后七份文件的独立副本 | 先解析图纸，再逐个只读重开零件，文件字节保持不变 |

~~~powershell
python -I -B examples/sw/forms/package.py $mode $source $index
# 对照已审查的输入确认 $approved，再使用全新的 $out。
$common = @('--controlled-local','--app',$app,'--tool',$tool,'--part',$part,'--assembly',$asm,'--drawing',$drawing)
python -B examples/sw/advanced/run.py @common --axis $mode --change-set $source --manifest $index --expect-sha256 $approved --out $out
python -I -B examples/sw/forms/audit.py $out
~~~

确认前一阶段的完整收据、文件、输入、事件、设置、会话身份及退出，才可转入下一阶段。任何异常均须先保全和核查，不自动重试。仅当完成全部功能、关闭文档、请求退出后发生 0xC0000005，且其他检查全部通过时，可用 audit.py 的 --functional 把功能结果和退出告警分列。原始错误仍保留，严格验收仍要求正常退出与严格收据。无项目插件也可在兼容环境下读取整套原生件。

## English quick start

Run the planner and tests above without CAD. Use millimetres in the ten-field JSON file. For a controlled native run use a trusted installation, blank templates and a compatible Chinese A3 first-angle sheet. Pin each fresh input directory separately, in order from form-build through form-draw to form-verify. Review each capture before moving on. Preserve any error and inspect the original process, settings, inputs and exit evidence. Recreate the drawing after dimension changes. The custom round-root thread and editable sketches are teaching examples. No manufacturing qualification is implied.
