# 交错轴减速与双凸轮直动机构

[零件与初始放置](discover.json) · [装配顺序](plan.json) · [独立运动要求](intent.json) · [多工位生成器](build.py) · [原生配合端口](../../../../native/mates/README.md)

输入轴沿 +X，输出轴沿 +Z。轴线互相垂直，沿 +Y 相距 40 mm。输入轴上的单头蜗杆带动 30 齿蜗轮。输出轴上同一凸轮零件的两个实例相差 90°。输入转过 30 圈，输出反向一圈。两个滑块各走约 6 mm，最大理想压力角约 13.485°。初始时第一路处于升程段，第二路停歇。正输入使凸轮相角减小，所以第一路此时向 −X 移动。

## 离线复跑

在源码根目录运行。以下命令只用 Python 和离线校验器。每次选择新的输出目录。

~~~powershell
$ex = './examples/sw/mates/radial_train'
$run = Join-Path './work' ('train-' + [guid]::NewGuid().ToString('N'))
$mr = './MechRunbook.ps1'
& $mr sw mate-catalog "$ex/discover.json" --out "$run/entities"
& $mr sw mate-compose "$ex/discover.json" --catalog "$run/entities/catalog.json" --plan "$ex/plan.json" --intent "$ex/intent.json" --out "$run/design"
$q = "$run/design/request.json"
& $mr sw mate-cam-cycle $q --mate Follower1 --intent "$ex/intent.json" --samples 720 --out "$run/cam"
& $mr sw mate-train-cycle $q --mate Follower1 --intent "$ex/intent.json" --samples 720 --out "$run/forward"
& $mr sw mate-train-cycle $q --mate Follower1 --intent "$ex/intent.json" --samples 720 --reverse --out "$run/back"
& $mr sw mate-prepare $q --out "$run/job"
& ./native/mates/Build.ps1 -Out "$run/check"
& $mr sw mate-validate "$run/job/job.json" --validator "$run/check/MateCheck.exe" --expect-dof 1 --simulate
~~~

也可在 Python 3.12 中使用同一套入口。

~~~python
from examples.sw.mates.radial_train.build import build
from mechrunbook.sw import mate_compose, mate_train_cycle

stock, plan, intent = build(stations=4, reverse=1)
design = mate_compose(stock, plan, intent=intent)
assert design["status"] == "COMPOSED", design["diagnosis"]["issues"]
series = mate_train_cycle(design["request"], intent, "Follower1", samples=720)
print(series["input_turns"], series["curve"][180])
~~~

### 按配合顺序读结果

1. 仅固定 Bed。Wall 用三个相互独立的基座平面定位。轴承由同心和端面重合组成，保留转动。支架可以完全约束，运动件不能额外固定。
2. Input、Output 分别装入 Wall 和 Bed。Worm 和 Wheel 通过锁转同心及轴向定位与各自的轴固联。两圆柱使用光滑外形，径向留 0.5 mm 间隙。传动依赖原生 Gear 配合。
3. 每个凸轮中心孔和输出轴锁转。两平面限定滑块的直线导向，销和滚子分别靠孔和端面定位。用凸轮实例的单一外侧样条面及滚子外圆建立原生 Cam Follower 配合。滚子与销默认锁转，允许切向滑动，不施加无滑动的纯滚约束。
4. 默认生成 10 种零件、14 个实例、30 项原生配合请求。局部运动诊断应只剩 1 个自由度。将两组 Sleeve 从 shaft_hub 改为 revolute 后保留两个滚子的独立自转，此时为 3 个自由度。

~~~powershell
python -B "$ex/build.py" --stations 2 --free-rollers --out "$run/free"
& $mr sw mate-compose "$run/free/discover.json" --plan "$run/free/plan.json" --out "$run/free-design"
& $mr sw mate-prepare "$run/free-design/request.json" --out "$run/free-job"
& $mr sw mate-validate "$run/free-job/job.json" --validator "$run/check/MateCheck.exe" --expect-dof 3 --simulate
~~~

生成器支持 1 至 12 个工位。--reverse 改变请求中的蜗轮传动方向。--free-rollers 省略不再成立的单输入意图。两种情况都应使用新目录。复制已有装配时按[受管副本编辑](../README.md)核对原始证据。

## 几何与方向约定

- worm_gear 的 a 是蜗杆，b 是蜗轮，均取圆柱面。numerator 为头数，denominator 为齿数，均为 1 到 1000000 的整数。各自局部轴向量的绝对值最大分量取正，并列时取排在最前的分量。转速沿各自变换后的有向轴投影。reverse 为 0 时，输出角速度等于输入角速度乘以负的头数齿数比。设为 1 时符号相反。两根轴须分别有独立转动支承。平行轴仍用 gear。
- radial_cam 用正方形局部包围框，width_mm 与 height_mm 相等。pitch_mm 是滚子中心到转轴的距离，按局部 +Y 起顺时针等角排列，72 至 1440 点，末尾不重复第一点。roller_radius_mm 是设计滚子半径。孔必须完全位于最小节径半径减滚子半径所得的圆内。每段以周期 Catmull–Rom 三次插值计算节曲线，向内法线偏置滚子半径后生成样条节点。检查内部极值、欠切、折返与孔余量。样条拟合可能偏离理想曲线。
- cam_follower 的 a 选 cam_path，局部 point_mm 为 [width_mm/2, height_mm/2, 0]，direction 为 [0, 0, 1]。b 选生成滚子的外圆柱面。须有轴向重叠、正确初始接触、固定中心转轴和过中心的径向直动导轨。合法停歇可从零速度起步。偏心圆盘仍须避开死点。径向型线端面用法向与位置选择，目录面积为节点弦段名义值。当前拒绝分裂侧壁、任意导入样条和径向型线的 mate-pick 投影选点。

## 两种角度与结果边界

mate-cam-cycle 的横轴为意图中的凸轮正角。cycle.csv 提供单副的理论升程、每弧度斜率、压力角和节曲线半径。mate-train-cycle 以实际指定的输入方向为准，计算到选定的参考凸轮转一圈。--reverse 在这条命令中反转输入。train.csv 每列对应一个非基座实例，转角单位为度，保留累计圈数，位移单位为 mm，均相对初始装配姿态。其他转速不同的轴未必在同一时刻回到初始角。

整列计算限一个独立旋转输入、定轴转动、直线导向和径向凸轮。先移除凸轮接触方程，分别求输入和各滚子行程的单位响应，再以每个凸轮的实际相位和传动方向组合各路位移。检查初始斜率、采样姿态下的刚性关系和限距。停歇处速度为零的支路仍可走出停歇。超出支持范围时拒绝。采样点之间的越限、实体碰撞和受力均未检验。

原生宿主按[受控装配流程](../../../../native/mates/README.md)创建零件和配合，复核持久引用、实际轮廓和初始接触，将文件迁移到独立目录再重开。新功能仅完成离线验证与接口编译。实际转向、样条接缝、实面配合、保存后手拖、全行程干涉及退出仍需实机验证。没有模拟齿形啮合、摩擦、自锁或接触力。

