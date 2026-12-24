# ServoAxis 全行程复算 · Full-stroke review

## 结论怎么读

`stroke.py` 读取已通过 [position.py](position.py) 严格核验的 `position` 或 `position-check` 运行目录。仅接受原始收据和正常退出。脚本不会启动 CAD、改动配合、写收据或执行实机超程。命令中的路径请指向对应的本地证据副本。

~~~sh
python -B examples/sw/axis/stroke.py PATH_TO_SITE
python -B -S -m unittest tests.test_axis_stroke
~~~

对本例名义轮廓，±65 mm 闭区间内 13 个实体实例共 78 对，分解后检查 162 对图元。61 对实体分离，16 对持续接触，1 对仅在端点接触，无体积穿透。分离对中最小间隙为丝杠与螺母孔之间的 0.1 mm。全体最小间隙为零。

**正端点没有余量。** 工作台沿 Z 的区间为 [83+q,143+q] mm。q=65 mm 时末端恰至 208 mm，与末端轴承座起面重合，两者在 Y 向重叠 16 至 18 mm。在负端点工作台与驱动端轴承座仍相距 6 mm。若要求非接触或考虑公差，需要另定限位并重新校核。此工具保留原始配合限值。解析反例将端点扩到 +66 mm 或 −72 mm 均可检出穿透。另一反例在中途加入窄挡块，两端均未接触，区间内发生穿透。

| 状态 | 含义 |
| --- | --- |
| PASS / 0 | 在下述名义模型内无正体积交叠，允许接触 |
| FAIL / 1 | 名义模型存在体积交叠，`q_mm` 给出一处见证 |
| ERROR / 2 | 前置证据、模型假设或输入检查失败 |

### 锁定原始行程做非接触检查

~~~sh
python -B examples/sw/axis/stroke.py PATH_TO_SITE --parent PATH_TO_PARENT --clearance examples/sw/axis/budget.json
~~~

`--parent` 复验显式指定的直接上游。可逐级复核。加上 `--clearance` 后，脚本从已核对的工作台和轴承座图元、原始配合提取 [83,143]、[12,208]、[−65,65] mm，要求两侧截面内部相交。输入仅接受 `schema`、`lower`、`upper`，禁止覆盖行程或几何。将[空白预算](budget.json)另存后，按[两端参数定义](../../verification/clearance.md)填写有依据的值。也可传 `-` 读取标准输入。

`nominal_sweep_status` 单列原始扫描结果。`axial_clearance` 逐端给出名义间距、已知损失下的上界、最坏间距、缺项和判定。总结果要求两项都通过。空白预算会得到名义 PASS、非接触 FAIL 和总退出码 1。正端名义已接触，工作台和末端座在 X 向重叠 −22 至 22 mm，在 Y 向重叠 16 至 18 mm。中心孔位于该带之外，名义重合面积为 88 mm²。负端 6 mm 能否满足要求仍待输入。即使全部损失为零，正端仍需要正的几何间距才能非接触。保持 +65 mm 时，若只考虑端面，正端几何间距必须大于总损失，且不得小于总损失加所需净空。任何结构调整还需重验其余干涉、支承和功能。

### 复算条件

1. 复核原生进程身份、加载的实例与配合、尺寸、文件及收据，核对 15 个配合和 14 个实例节点。AxisFrame 是装配节点，统计实体时不重复计入。只读取本次提供目录内的运行证据。上游证据链如需复核，另用 `position.py SITE --parent PARENT`。
2. 从保存位置读回的位姿中扣除四个平移件的实测行程，回推原点并要求与名义整数坐标差小于 0.000001 mm。按 [Axis.cs](../../../native/swexamples/Axis.cs) 和 [AxisAssembly.cs](../../../native/swexamples/AxisAssembly.cs) 重建名义图元，复核特征名称、独立计算的体积和局部质心。回转件的截面均绕 Z 轴对称，任意转角保持占据区域不变。
3. 用三个棱柱组成开槽滑块，保留导轨接触面。电机壳保留倒角和中心孔。丝杠按轴颈、轴肩和杆段分开。凸多边形用分离轴与边到顶点的距离，圆和圆环用半径平方区间。当孔会影响多边形分离判断且无法解析时拒绝。名义接触判定使用整数或分数，显示距离才取平方根。
4. 对每对图元设轴向区间分别为 [a0+va q,a1+va q]、[b0+vb q,b1+vb q]。体积交叠要求横向截面内部相交且 b0−a1 < (va−vb)q < b1−a0。将该开区间与给定闭行程相交，单独处理相同速度。输出保留每对实体最严重的一对图元及其行程见证。`pieces` 从 0 编号。

结论以名义图元和纯轴向联动为前提。位姿、体积与质心等读回量不能唯一确定实体表面。这里没有连续调用 CAD 内核，也没有验证真实螺纹、滚珠、公差、弹性变形、磨损、热漂移或控制超调。原生干涉计数仅对应实际采样位姿。任何输出均不构成制造或安全放行。

## English

### Require noncontact with the recorded limits

Use the command with `--parent` and `--clearance` above. The former rechecks the supplied immediate parent. The latter uses the verified table, bearing faces and mate limits, checks transverse overlap and locks the three intervals to [83,143], [12,208] and [−65,65] mm. Copy the [blank budget](budget.json) and supply only `schema`, `lower` and `upper` as defined in the [clearance guide](../../verification/clearance.md). A dash reads stdin. Geometry and travel overrides are rejected.

Both `nominal_sweep_status` and `axial_clearance.status` must pass. With the blank budget the nominal sweep passes and the combined check fails with code 1. The upper faces coincide across x from −22 to 22 and y from 16 to 18 mm, outside the bore, giving 88 mm² of nominal contact. The lower 6 mm gap still needs verified inputs. At unchanged travel the upper nominal gap must exceed the closing losses and also meet their sum plus the required clearance. Any geometry change requires fresh checks of supports, function and other interferences.

### Nominal sweep only

Run the commands above on a local copy of a strict `position` or `position-check` session. The audit requires a successful host exit and the original receipt. It starts no CAD process and writes no evidence. Run `position.py SITE --parent PARENT` separately to replay the parent evidence.

The nominal closed interval of ±65 mm contains **no positive-volume penetration** across 13 solid occurrences, 78 occurrence pairs and 162 primitive pairs. Of the 78 pairs, 61 stay separate, 16 remain in contact and one touches at the positive endpoint. The smallest gap among separated pairs is 0.1 mm at the nut bore. Overall clearance is zero. At q=65 mm, the table end at 143+q reaches the end bearing at 208 mm, with Y overlap from 16 to 18 mm. The opposite stop leaves 6 mm to the drive bearing. Review travel limits before requiring contact-free operation or manufacturing allowance. The offline tests detect both +66 mm and −72 mm overtravel and an internal obstruction missed by checking endpoints alone.

The script replays the original evidence, 15 mates and 14 occurrence nodes, counting the frame assembly only as a container. It subtracts the saved travel from four sliding parts and requires reconstructed origins within 0.000001 mm of nominal whole-mm coordinates. Feature names, volumes and local centroids corroborate the extrusion recipes in the two linked source files. Rotating sections are axisymmetric. Three prisms represent each grooved slider. The motor bevels, center bores, screw shoulder and shaft segments are retained.

Convex cross sections use separating axes and point-to-edge distances. Circular sections use squared radial intervals. Unresolved bore cases fail closed. Integer and rational comparisons distinguish penetration, touch and separation. For axial intervals [a0+va q,a1+va q] and [b0+vb q,b1+vb q], interiors overlap precisely where b0−a1 < (va−vb)q < b1−a0. Intersect with the closed travel interval and require overlapping transverse interiors for penetration. Equal speeds preserve relative position. Each pair reports a worst primitive pair and a witness. Indices start at zero.

PASS / 0 allows contact. FAIL / 1 gives a penetration witness. ERROR / 2 means the evidence or model checks failed. Results depend on the stated nominal geometry and pure axial motion. Mass properties and transforms cannot uniquely determine a solid. Native CAD interference readings cover sampled poses only. Thread detail, rolling elements, tolerances, flexure, wear, temperature and control overshoot are outside scope. No engineering or safety release is granted.
