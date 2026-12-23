# 两个独立输入的装配 / Two independent inputs

底板上有两根同文件的摆臂，其中一根绕自身轴线转过 180° 安放。另有一块可沿 X 方向滑动的滑台。任务是让指针与输入臂反向变速，同时使滑台独立运动。示例几何只表达支承和运动关系，不含实际轮齿。

The base carries two occurrences of one arm file. One arm is placed at 180°. The dial should rotate opposite the input arm at 1.5 times its speed. The slide must move independently along X. These solids model supports and motion, without gear teeth.

| 输入 / Input | Motor (rad/s) | Slide (mm/s) | Dial (rad/s) |
|---|---:|---:|---:|
| Motor | 1 | 0 | −1.5 |
| Slide | 0 | 1 | 0 |

## 从初始位姿推断配合 / Infer the mates

从项目根目录调用。每次写入使用新目录。Run these commands from the repository root using fresh output directories.

~~~sh
python -B -m mechrunbook sw mate-plan examples/sw/mates/independent_axes/discover.json --intent examples/sw/mates/independent_axes/intent.json --out work/two-inputs
python -B -m mechrunbook sw mate-diagnose work/two-inputs/request.json --intent examples/sw/mates/independent_axes/intent.json
~~~

检查 `work/two-inputs/report.json`，再核对每个实例的响应。预期 4 实例、8 项配合，约束秩 16，两个瞬时自由度，输入秩 2，未受控自由度 0。只看总自由度无法确定两输入互不影响。

Check each response against the table. Expect four occurrences, eight mates, constraint rank 16, two instantaneous degrees of freedom, input rank two and no uncontrolled motion. Counting degrees of freedom alone cannot detect unwanted coupling.

## 同时修复两个问题 / Repair two faults

[待修装配](damaged.json)缺少滑台的一项导向约束，齿轮配合的方向和比例也写错了。保留独立编写的[运动目标](intent.json)。第一条命令应返回 `FAIL` 和退出码 1，随后两条应得到 `PREPARED` 和 `OK`。

The [damaged draft](damaged.json) lacks a slide guide plane and has the wrong direction and ratio on one gear mate. Use the original [motion targets](intent.json). Expect exit code 1 and `FAIL` on the first command, then `PREPARED` and `OK`.

~~~sh
python -B -m mechrunbook sw mate-diagnose examples/sw/mates/independent_axes/damaged.json --intent examples/sw/mates/independent_axes/intent.json
python -B -m mechrunbook sw mate-autofix examples/sw/mates/independent_axes/damaged.json --intent examples/sw/mates/independent_axes/intent.json --out work/two-fixed
python -B -m mechrunbook sw mate-diagnose work/two-fixed/request.json --intent examples/sw/mates/independent_axes/intent.json
~~~

`work/two-fixed/patch.json` 应有一项新增和一项替换。只改其中一项，另一处故障仍会使诊断失败。修复作业在 `job/job.json` 中。离线结果仅限给定位姿，须另行验证实体配合、干涉和实际运动。

The patch adds a guide plane and replaces the gear mate. Either change on its own still fails diagnosis. Inspect the staged job at `work/two-fixed/job/job.json`. These checks concern one pose. Verify physical mates, clearance and actual motion separately.
