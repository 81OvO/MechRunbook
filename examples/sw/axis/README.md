# 伺服滚珠丝杠模组

在新建的本地目录内试验一套合成的、Z 轴直线进给的双导轨机构。轴向尺寸用 mm，导程用 mm/转，角度用度，质量用 kg，惯量用 kg·m²。仅接受经核准的空白模板及本例的已核对输入。不要指向客户装配、正在使用的工作目录或不可信文件。

[导程编辑、视口联动和重开](POSITION.md) · [名义全行程与两端余量复核](stroke.md)

## 单独运行的操作

| --axis | 输入 | 结果 |
|---|---|---|
| probe | 无上游 | 轴承座、丝杠、独立螺母的最小传动，保存、重开与正反向视口拖动 |
| build | 无上游 | 11 种零件、13 个实例、固定机架子装配、顶层机构和重开记录 |
| draw | 仅含模型的受检目录 | 从副本创建两张原生工程图与同名 PDF，重开并复核装配 |
| variant | 受检模型或完整受检目录 | 在新副本编辑丝杠属性、总成配合和导程属性。已有原图时保留原图，暂不带旧 PDF，待 update 刷新 |
| update | 带图的 variant 受检目录，或无图变型与其原始图纸的两个受检目录 | 原位更新副本中的两张原图，检查新导程关联、明细表、尺寸及气泡，重新导出 |
| verify | 受检目录或另行核实的完整文件夹 | 复制后只读实开、双向拖动、平台反驱、上下限保持与四点干涉，有图时一并实开 |
| inspect-drawings | 含图和 PDF 的受检目录 | 只读核对原生图纸的模型引用、剖视、尺寸、明细表、气泡和导程 |

每项在新会话执行，互斥门、专属 Windows Job、窗口/PID 核验、私有桌面、事件和设置快照继续使用[受控原生入口](../advanced/README.md)。只能在已获授权、有人监督、非提权、没有其他 SOLIDWORKS 实例的专用 Windows 环境中执行。禁止将项目加载项接入该试验。出现异常立即保留目录，先检查进程、事件、输入、环境和异常原因。功能与宿主退出可按下文分项复算，不得自动重放。

## 调用示例

从源码根目录执行。先按原生入口说明配置可信的程序路径、三份空白模板和本机互操作程序集，执行独立构建与隔离演练。以下各项都可单独调用。参数示例中的路径变量均需明确赋值，禁止同时操作两个会话。基线采用 4，变型采用 5，其他值需重验。不要在已有批次目录上重跑。

~~~powershell
$runner = 'examples/sw/advanced/run.py'
$common = @('--controlled-local','--app',$app,'--tool',$tool,'--part',$part,'--assembly',$assembly,'--drawing',$drawing)
python -B $runner @common --out $newRun --axis build --lead-mm 4
~~~

也可用下列任一操作。source 是含 checked.json 的上游运行目录。先查验原始记录及上游退出状态，切勿人工构造通过标志。通过图纸检查之前，不应把变型副本作为工程图成品。

~~~powershell
python -B $runner @common --out $drawn --axis draw --source $newRun --lead-mm 4
python -B $runner @common --out $reopened --axis verify --source $drawn --lead-mm 4
python -B $runner @common --out $changed --axis variant --source $reopened --lead-mm 5
python -B $runner @common --out $updated --axis update --source $changed --lead-mm 5
python -B $runner @common --out $checked --axis verify --source $updated --lead-mm 5
~~~

若变型在制图前已完成，可用同一个 update 命令为这份变型关联原图。在下例中，`$variantModels` 是已验收的无图变型运行目录，`$originalSheets` 是变型前完整图纸的合格运行目录。两者均须包含 checked.json、退出与事件记录和实测文件。导程参数取变型后的值。

~~~powershell
python -B $runner @common --out $newUpdate --axis update --source $variantModels --drawings-from $originalSheets --lead-mm 5
~~~

`--drawings-from` 只用于 update，不能与接收清单参数合用。程序先分别复算两次运行，要求含图目录的 13 个模型散列与变型前的 13 个散列逐项一致，并核对新旧导程。然后在全新输出目录的 `paired-input` 中复制 13 个变型模型和两张原生工程图。原 PDF 留在上游，更新从工作副本重新导出两份 PDF。配对目录保留供追溯，其中的图纸仍是更新前的版本。成品应从通过检查的 `lab/models` 读取。

`before.json` 的 `source_sha256` 记录实际传入的 15 个文件，`paired_parents` 分别记录两次上游运行的位置、导程、原件和证据散列。退出后 `after.json` 的 `variant_parent_unchanged`、`drawings_parent_unchanged` 和 `source_unchanged` 必须全部为真。任一上游退出异常、文件变化、索引有重复键或版本字段不符合整数格式，均无法通过对应检查。

另有只读整包接收入口。独立核实 15 份 CAD 与两份 PDF 后，用 --intake 指定只含这 17 个文件的目录，--manifest 指向独立索引，--expect-sha256 传入从可信渠道取得的索引摘要。索引格式为 {"schema":1,"files":{"叶文件名":"小写 SHA-256"}}，实际列齐 17 项。此组合只供 verify 或 inspect-drawings 代替 --source 使用。接收复验只证明这一份内容在新会话中的表现，不能改变任何上游失败判定。另一个[声明图](graph.json)供 sw package-index 和 sw package-check 使用，仅核实 CAD 清单，二者格式不同。

~~~powershell
python -B examples/sw/axis/audit.py $checked
python -B -m mechrunbook sw package-index examples/sw/axis/graph.json --folder "$checked/lab/models" --out $index
python -B -m mechrunbook sw package-check $index --folder "$checked/lab/models"
python -B -m unittest tests.test_servo_axis
~~~

## 分项复算

在源码根目录执行下列命令。将 $run 指向一次单独的伺服模组运行目录。此命令只读取本地记录，无需启动 SOLIDWORKS。

~~~powershell
python -B examples/sw/axis/audit.py $run --functional
~~~

| functional_status | exit_status | strict_receipt | 含义 |
|---|---|---|---|
| PASS | PASS | true | 功能通过，正常退出，原严格收据通过复核 |
| PASS | WARNING | false | 功能通过，宿主在关闭文档后退出时报 0xC0000005，保留退出告警 |

两种情况分项命令都返回 0。仅当两级监督一致确认上述退出码，操作完成、保存重开、文档关闭和退出顺序明确，且进程、专属 Job、模块、输入、环境、事件、文件内容与原始轨迹均通过复算，才能给出告警这一行。其他异常、提前退出或证据不全均不能得到功能通过。该命令只适用于表中的单次操作。

请保留完整目录，特别是 execute.json、before.json、after.json 和 lab 下的 owner.json、ready.json、三份 modules-*.json、监督与工作进程记录、事件、结果和全部模型。告警轮保留原始监督与工作进程返回码 2、宿主退出码和原始错误。原生程序在检查退出码后才会写入 bytes_unchanged，告警轮缺少该字段时，分项命令仍会核对外层输入、模板及文件摘要。它不会补写 checked.json。默认审计和后续 --source、--drawings-from 仍要求正常退出及原严格收据。若为整包接收，可同样追加 --intake、--manifest、--expect-sha256 核对原件。

## 图纸和证据范围

从中文毫米制空白模板开始，图纸需带有名称、代号、质量和图纸比例的关联题栏，支持第一角法、A3 横向和零件级明细表。模板格式、图框文字和默认方向随安装环境变化，先核实本机模板。保存原生图后再将图纸用 OpenDoc7 完整解析、只读重开和重建，按重开结果导出 PDF。核对关联题栏质量与逐实例实体质量之和、明细表的导程属性及每个气泡的实际目标。新会话接收时先打开图纸再检查运动，避免已加载的同名模型影响引用判断。制图接口依赖可显示的已解析视图。

在新位置执行离线复算时，把 audit.py 与 graph.json 放在同一目录，保留整个原运行目录和已有的 checked.json。离线命令可核验记录内部一致性与内容摘要，不能凭自身证明来源或替代新机验证。图纸和 PDF 的文字、线条、标注及出图可读性还需独立复核。原生检查确认关联不代表宿主通过退出审计。

## 如何解读读数

- 读 lab/events.jsonl 的 axis_create_lead、axis_lead 和 axis_dim_set。通过原生机械配合写入后，某些版本会保留默认 1 mm/转。代码只在识别到唯一配合尺寸并核实单位后，修改该尺寸并重建。独立读取重开定义和实际运动，两者均需符合输入。程序只在初装时设置初值。
- lab/results.json 记录原生 4×4 变换数组、运动采样、实体属性、配合和校验摘要。正反向各记录四个按住点、释放和重建。按 Δz = 导程 × Δθ / 360 复算螺母轴向位移，反向用本段起点。反驱用平台输入，将两次指令分别推到 ±80 mm，限位为 ±65 mm。大行程反驱检查模 360° 的角相位，不能从稀疏采样推出每个整圈。干涉按离散姿态记录，未做连续扫掠。
- 原生零件采用可编辑的草图和实体特征。尺寸与初值集中在 Axis.cs、AxisAssembly.cs，行程和结构尺寸存在关联，修改时需同时修订设计校核、特征和图纸。当前运行参数开放导程，其他几何未形成全约束尺寸系列。丝杠以光轴、螺母以简化孔表达，轴承座和联轴器按等效实体表达。滚道、滚珠、回流、接触、预紧与紧固件细节均省略。使用设计密度，公差、材料与制造签审待定。
- [同机构联仿](../../adams/axis/README.md)以核实的重开读数换算常量。模型变动后重新生成并计算，软件联仿与实际电机验证分开。人工拖动、跨机验证、连续防碰与制造批准也分别记录。
