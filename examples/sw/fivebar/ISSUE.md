# 双输入五杆的交付与迁移 / Issue and relocation

以下命令从源码根目录运行。先核准专用本地环境、正式版程序、模板和互操作程序集，按[受控准备](../advanced/README.md)构建当前源码的 ExampleLab 并用同一执行文件完成隔离演练。仅主线在非提权会话串行运行。若已有 CAD 实例、其他操作、加载项注册或异常，停止并检查。每轮使用全新输出路径，不恢复或修改用户文档。切勿将下列分步核验连接成无人值守批处理。

Run from the source root on an authorized local system. Follow the [controlled setup](../advanced/README.md), verify the executable and templates, and pass the isolation rehearsal with the same freshly compiled host. Use an unelevated account, one supervised operation at a time, and a new directory each time. Stop and inspect any existing session, unexpected add-in registration, incident or failure. Keep the original records. Never automate retries.

## A　新建、试改与出图 / Create, edit and publish

~~~powershell
$common = @('--controlled-local','--app',$app,'--tool',$tool,'--part',$part,'--assembly',$asm,'--drawing',$drawing)
python -B examples/sw/advanced/run.py @common --axis five-issue --out $issue
~~~

检查原始返回、两路进程身份与退出、事件日志、窗口、输入、环境、空 Job 和收据。完成后运行以下离线复算。

Inspect both process and exit observations, logs, viewport ownership, inputs, settings, empty Job and receipt. Then replay offline.

~~~powershell
python -I -B examples/sw/fivebar/issue.py $issue
~~~

- 新建右连杆 CouplerR.SLDPRT，编辑 MR_Arm 拉伸深度 6 → 5.5 → 6 mm。每次强制重建并核对单实体尺寸和体积。实际测量重新打开的公称零件。其余草图未声明完全尺寸约束。
- 刚性对照 FiveRigid 和可动总装 FiveBar 各有五个同心、四个端面重合配合。柔性正常位形的四个运动体共十二个平面坐标，五个转动副给出十项独立约束，保留两个输入自由度。
- 按[原生五杆](README.md)测 44 帧，核对原生视口拾取、左右双向输入、腕点闭合、两方向独立性和九个离散姿态干涉。直接拖子级时重建前的旧位姿单列。仅新插入且尚未配合的自由件可赋初始变换。随后完全依靠原生配合求解。重建后实际保存偏离原位的顶层总装，关档并只读重开。
- A3 第一角法三视图、题栏和仅零件明细表关联模型。五行显示序号、零件代号、数量和 MR_Role 属性，按实例与文件路径复查。机构参数是说明文字。只从重开的图纸导出 PDF，交付前另查图面。齿轮、探杆、紧固、防脱、润滑及加工细节未建模。

The right coupler's MR_Arm extrusion is changed from 6 to 5.5 mm and back before saving. Each rebuild checks one solid, its span and volume. Read the nominal dimension again from disk. This tests an editable feature. Sketches may be underdefined.

Four moving bodies in the plane have twelve coordinates. Five revolute joints impose ten independent equations at regular poses. The rigid control prevents movement. The flexible subassembly allows two inputs. Check the nine native mates, 44 viewport samples, both input directions and nine discrete interference positions. Delayed upper-link responses during direct crank dragging are counted separately. Only initial placement of unmated components writes transforms. The issued top assembly is saved away from home and reopened read-only.

Three A3 first-angle views, title fields and the parts-only BOM reference the model. Check all five rows against occurrences, paths and roles. The mechanism dimensions are explanatory text. Inspect the PDF visually. Gears, probe, fasteners and production details are outside this demonstrator.

## B　独立重开 / Independent read-only reopen

A 严格复核通过后，将 A 的 lab/models 十件逐一复制到独立空目录，核每件摘要。索引必须在该目录外。将独立审查后的清单 SHA-256 赋给 $approved 。复核 B 时显式提供 A 的完整证据目录。

After strict acceptance of A, copy the ten files from its lab/models into a new independent folder. Verify every digest, including the drawing and PDF. Keep the manifest outside that folder. Supply the independently reviewed manifest digest as $approved. The offline pair check requires both complete evidence directories.

~~~powershell
python -I -B examples/sw/fivebar/package.py five-reopen $copy $index
~~~

~~~powershell
python -B examples/sw/advanced/run.py @common --axis five-reopen --change-set $copy --manifest $index --expect-sha256 $approved --out $reopen
~~~

~~~powershell
python -I -B examples/sw/fivebar/issue.py $reopen --parent $issue
~~~

B 先全解析重开图纸，然后独立核右连杆、两种装配、实际保存位姿、引用和 BOM。两轮须不同进程、作业和目录。全部字节一致，关节闭合、保存及迁移位置误差限为 0.001 mm，角度差限为 0.001°。重开后可在 FiveBar.SLDASM 正视图拖动任一顶层开槽杆边缘。勿误选刚性对照。

B resolves the drawing first, then checks the right link, both assemblies, actual saved pose, component references and BOM. Separate process, Job and folder identities are required. File digests must match. Pose and closure tolerances are 0.001 mm and 0.001°. To explore motion, open FiveBar.SLDASM and drag the solid edge of a slotted upper link in front view.

仅关档并请求退出后出现且其他检查全部完整通过的 0xC0000005 可附加 `--functional` 分列告警。原 ERROR/2 保留，不补收据，不作为严格来源。0xC0000374 不适用。离线复核不认证来源。未验证真人手拖、异机、连续三维碰撞或安全与制造放行。

Use `--functional` only to separate a fully evidenced late 0xC0000005 after document closure and the normal exit request. Retain ERROR/2. No replacement receipt or strict source is permitted. Heap corruption is excluded. Offline review cannot authenticate the evidence. Programmed viewport input does not establish human dragging, portability, continuous 3D clearance, safety or manufacturing readiness.
