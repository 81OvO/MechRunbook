# 装配求解、装入顺序与干涉 / Assembly planning and verification

从 [drive.json](drive.json) 开始。机座固定，轮与滑块分别绕 Z 转动和沿 X 滑动，设计者给出每度 0.1 mm 的理想传动约束。180° 时滑块相对初始位移 18 mm。机座上表面允许两个安装面接触。传动内部结构、摩擦和承载由设计者另行验证。

The example couples one rotation and one translation on a fixed deck. The ideal relation leaves one free coordinate. Five wheel angles drive the block through 18 mm. The deck may touch each mounted solid. The equation alone cannot establish that a physical transmission is present or correctly sized.

~~~sh
python -B -m mechrunbook assembly tools
python -B -m mechrunbook assembly run examples/assembly/drive.json --out study
python -B -m mechrunbook assembly verify study
~~~

Python 3.12 与 [solid 的可选 OCP 环境](../../docs/solid.md)。两套隔离 PowerShell 启动器均读取进程内的 MECHRUNBOOK_OCP。使用新输出目录。核对时建议加 `--expect-sha256` 和首次输出的 manifest_sha256。输入和展开后 JSON 均限 1 MiB。

Use the same Python 3.12 and OCP environment as the part builder. For Windows PowerShell or PowerShell 7, set MECHRUNBOOK_OCP to the trusted, absolute parent of OCP. Supply the original digest via `--expect-sha256` when verifying. Both the source and expanded JSON must fit within 1 MiB.

~~~python
from pathlib import Path
import json
from mechrunbook import assembly

spec = json.loads(Path("examples/assembly/drive.json").read_bytes())
result = assembly.run(spec, out="api-study")
checked = assembly.verify("api-study", expect_sha256=result["manifest_sha256"])
print(checked["status"], checked["motion"]["dof"], checked["collision"]["order"])
~~~

## 输入 / Inputs

- `schema` 固定为 1。每个 parts 条目需要 solid 实体配方和正密度 density_kg_m3。实例名与零件名使用英文字母开头的 ASCII 字母、数字及下划线，限 64 字符。零件须全部引用。Use one local solid and a positive density in kg/m³ per part. Reuse it through any number of instances within the 64-node limit.
- `nodes, relations, drives, expected_dof` 见[运动学](../../docs/assembly-motion.md)。先确定父级坐标、运动范围与约束，再给定驱动值。Declare a rooted tree, the intended mobility, joint equations and samples. The solver checks the declared ideal relations. It does not infer joints from nearby surfaces.
- `sequence, contacts, clearance_mm` 见[装入与干涉](../../docs/assembly-collision.md)。核对允许贴合的面所在实体对，指定每件装入方向和先决条件。Review contact exceptions at body-pair level. Unspecified paths stay unchecked. Test fixture, tool access and fasteners separately.

## 判读 / Reading a result

退出 0 表示工具目录或已声明的离散检查通过。退出 1 保留设计失败和证据。退出 2 表示输入、几何或交付错误。检查 result.json 的 motion、collision 和 issues。bom.csv 统计数量与质量，重叠件也分别计入。assembly.step 是首帧静态多实体，顺序及可动关系在 input.json 和 result.json 中。无可解帧时不输出 STEP。改变 drives 后重新运行可生成新位姿。样本之间的行为和实际装入仍需验证。

Exit 0 indicates discovery or successful declared checks. Exit 1 retains a design failure. Exit 2 indicates a request, kernel or integrity error. Check the full result even when replay succeeds. The BOM counts each instance independently. The STEP file is a stationary, multi-solid first pose, omitted for unsolved systems. Edit the drives in a new request to move the model. No native CAD mates, continuous sweep proof or safety approval are implied.

为便于同进程复算，STEP 文件头使用固定占位时间 2000-01-01，产品和实例序号从本文件重新计数。实际冻结时间见包记录。The STEP header uses a placeholder date (2000-01-01) and per-file product and occurrence numbering for reproducibility. Refer to the package receipt for the actual freeze time.
