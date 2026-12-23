# 两级齿轮、偏心盘凸轮与直动从动件

想知道输入轴转一圈时，滑块会走多少？先看减速比，再按凸轮相位求位移。滑块的速度随相位变化，初始速度比只能描述这一瞬间。

[零件与初姿](discover.json) · [配合顺序](plan.json) · [运动要求](intent.json) · [齿轮列生成器](bank.py)

## 从装配计划到位移曲线

在仓库根目录用 PowerShell 和 Python 3.12 运行。每次选择一个新目录。前两步只用标准库。

~~~powershell
$ex = './examples/sw/mates/cam_train'
$d = Join-Path './work' ('cam-' + [guid]::NewGuid().ToString('N'))
python -B -m mechrunbook sw mate-compose "$ex/discover.json" --plan "$ex/plan.json" --intent "$ex/intent.json" --out "$d/design"
python -B -m mechrunbook sw mate-cam-cycle "$d/design/request.json" --mate Follower --intent "$ex/intent.json" --samples 360 --out "$d/curve"
~~~

组合返回 COMPOSED，初姿诊断为 OK。打开新目录中的 curve/cycle.csv 查看 361 行数据。cam_deg 是凸轮相对装配初姿的角度。travel_mm 是沿导轨正向的相对位移，slope_mm_per_rad 是每弧度凸轮转角对应的瞬时位移导数，pressure_deg 是接触法线与导轨的锐角或零。样本间隔数允许 12 至 4096。首尾都写入以便检查闭合。

接下来可在 Windows x64 上编译离线校验器并运行模拟。无需商业软件，不运行 CAD 宿主。

~~~powershell
./native/mates/Build.ps1 -Out "$d/bin"
python -B -m mechrunbook sw mate-prepare "$d/design/request.json" --out "$d/job"
python -B -m mechrunbook sw mate-validate "$d/job/job.json" --validator "$d/bin/MateCheck.exe" --simulate --expect-dof 1
~~~

| 部位 | 安装方式 | 输入轴以 +1 rad/s 转动时的初始响应 |
|---|---|---:|
| Input 与 First | 机座支承，主动轮锁转 | +1 rad/s |
| Counter、Wheel 和 Second | 第一级 24/48，两个轮共轴锁转 | −0.5 rad/s |
| Output、Bull 和 Cam | 第二级 24/72，凸轮偏心 4 mm | +1/6 rad/s |
| Slide、Pin 和 Roller | 直导轨沿 +X，滚子外圆与凸轮外圆相切 | −2/3 mm/s |

9 种零件、12 个实例、25 项配合。约束秩为 65，瞬时自由度为 1。两级外啮合后，输入轴转六圈对应凸轮同向一圈。轮体按圆盘建模，节圆传动比单独声明，没有齿面接触求解。

## 如何定义凸轮配合

在 plan.json 指定一条普通配合，引用 entities 中的两个选择器。

~~~json
{"id":"Follower","kind":"cam_follower","a":"CamRim","b":"RollerRim"}
~~~

- a 为偏心圆盘、b 为从动件。两者只支持生成圆盘的单一外圆柱面。两轴平行，外圆轴向范围要重叠，中心线距离等于半径之和。禁止选内孔、调换角色或给出 alignment。宿主请求最近对齐。
- 先安装偏心盘的转轴和从动件的直线导轨。传动本身不承担支承。初姿必须能传递法向速度。若遇 cam_dead_center，请更换起始相位并同步初始姿态与运动要求。经过行程端点时瞬时速度为零是正常现象。
- 示例将滚子与销锁转，便于隔离检查升程。此时外圆允许相对滑动。若需保留滚子自转，把 Sleeve 从 shaft_hub 改为 revolute，重新组合时去掉原来的 --intent，用 --expect-dof 2 复核。多出的自由度是独立自转。该配合未施加纯滚动或摩擦约束。
- mate-cam-cycle 接受通过独立运动诊断的 assemble 请求，要求凸轮以 rotation、从动件以 translation 描述。以凸轮轴和导轨为基准，求两圆外切时的连续接触分支。松开滚子后不能套用锁转版本的运动要求。命令只分析选中的接触副，不能判定其他支路的行程、限位或干涉。

## 如何核对整圈

以凸轮轴为原点，导轨正向为横轴。偏心距 e 为 4 mm，导轨有向偏置 b 为 4 mm，两半径之和 R 为 25 mm。初姿凸轮圆心在 (0,4)，滚子圆心在 (25,4)。凸轮转角 θ 使用弧度。

~~~text
u = −4 sin θ
v =  4 cos θ
s = u + sqrt(R² − (b − v)²) − 25
~~~

整圈能保持外切需要 R 大于 |b| + e，并留出数值容差。工具按初始所在侧选根，镜像布置可走另一侧。相位极值由圆心共线条件求得，与采样数无关。此例位移范围为 −4.384472 至 +3.722813 mm，行程 8.107285 mm，最大压力角约 18.663°。只有导轨通过凸轮转轴时，行程才简化为两倍偏心距。

## 扩大到数十级传动

[bank.py](bank.py) 生成普通装配输入。改动 --stations 即可试 2 至 95 个轴位。以下命令接着使用前面建立的离线校验器。

~~~powershell
python -B "$ex/bank.py" --stations 71 --out "$d/bank"
python -B -m mechrunbook sw mate-compose "$d/bank/discover.json" --plan "$d/bank/plan.json" --intent "$d/bank/intent.json" --out "$d/train"
python -B -m mechrunbook sw mate-prepare "$d/train/request.json" --out "$d/large"
python -B -m mechrunbook sw mate-validate "$d/large/job.json" --validator "$d/bin/MateCheck.exe" --simulate --expect-dof 1
~~~

71 个轴位由 1 个机座、71 根轴和 71 个轮组成。共 143 个实例、354 个配合。70 对齿轮交替采用 20/40 和 40/20 的比例，首末轮同向等速。只固定机座，瞬时自由度为 1。作业最多允许 192 个零件定义、192 个平铺实例和 512 项展开后的配合，仍须满足 1 MiB 限制。

**实机边界**　上述结果来自离线方程和故障模拟。实体角色、配合创建与保存重开、拖动方向、稳定性、间隙和干涉均须在真实客户端核实。没有建模任意轮廓、多段样条、弹簧预紧或动态失接触。
