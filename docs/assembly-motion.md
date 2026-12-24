# 装配运动与自由度 / Assembly motion and mobility

## 关节和坐标系 / Joints and frames

取一个固定根节点，`parent` 为 `null`。其余节点通过父节点 ID 相连。可按任意顺序列出，求解时先父后子。每个节点的 `part` 指向一个零件，各实例可共用零件。省略 `joint` 时，节点固定在父坐标系内。节点的 `xyz` 是零位局部原点，默认 [0,0,0]。`basis` 的三个**列向量**依次是局部 X、Y、Z 轴在父坐标系中的方向，默认为单位阵。根节点相对世界坐标系定位。

Use one fixed root with `parent` set to `null`. Every other node names its parent. List instances in any order. Evaluation visits parents before children. Instances may share a `part`. Omitting `joint` fixes the node to its parent. At zero travel, `xyz` locates the local origin, default [0,0,0]. The three **columns** of `basis` are the local X, Y and Z unit axes expressed in parent coordinates, default identity. The root is placed in world coordinates.

- `slide` 沿父坐标系中的 `axis` 平移，单位 mm。 / A slide translates along the supplied parent-space `axis` in mm.
- `turn` 绕父坐标系中的 `axis` 按右手定则旋转，单位度。轴线通过 `pivot`，默认通过 `xyz`。原点和三个基向量一起转动。 / A turn rotates the origin and basis about the parent-space `axis` through `pivot`, defaulting to `xyz`. Positive angles follow the right-hand rule in degrees.
- 轴方向会归一化。可给出严格递增的 `limits` 两端值，端点可取。越限时保留实际指令坐标与问题帧，不截断、不取角度余数来规避限位。缺少限位的关节列在 `unlimited`，其可用行程仍需工程核实。 / Axes are normalized. Optional `limits` are strictly increasing and inclusive. Out-of-range samples retain their commanded coordinates and frame indices. The solver checks unwrapped angles. Joints with no declared bounds appear in `unlimited` and still require travel review.

## 关系与驱动 / Relations and drives

下面的输入片段指定每转前进 5 mm、零角偏置 2 mm 的关系。它只需标准库即可求解。完整装配还需为各节点提供对应零件和装配顺序。

This motion-only example advances 5 mm per revolution with a 2 mm offset at zero angle. It uses only the Python standard library. A complete assembly also needs part definitions and a sequence.

```python
from mechrunbook.assembly.motion import solve

nodes = [
    {"id": "bed", "part": "Frame", "parent": None},
    {"id": "rotor", "part": "Shaft", "parent": "bed",
     "joint": {"type": "turn", "axis": [1, 0, 0], "limits": [0, 360]}},
    {"id": "car", "part": "Block", "parent": "bed",
     "joint": {"type": "slide", "axis": [1, 0, 0], "limits": [2, 7]}}
]
relations = [{"terms": {"car": 360, "rotor": -5}, "rhs": 720}]
motion = solve(nodes, relations, {"rotor": [0, 180, 360]}, expected_dof=1)
assert not motion["issues"]
assert [f["q"]["car"] for f in motion["frames"]] == [2, 4.5, 7]
```

每个活动关节提供一个标量坐标，名称等于节点 ID。每行关系为 Σ(系数 × 关节坐标) = `rhs`。混合 mm 和度时，设计者提供换算和符号。用解析数值的十进制文本转换为分数后消元。对需要精确比例的约束，建议写整数系数，避免提前舍入。坐标系变换仍用浮点。驱动前的设计自由度为活动关节数减去关系矩阵秩 `rank`。`free_joints` 是一组可选自变量，实际可选择其他独立关节驱动。`driven_rank` 包括驱动行，`remaining_dof` 是驱动后未确定的自由度。限位只用于逐帧校核，不改变等式秩。

Each moving joint contributes one scalar coordinate keyed by node ID. A row states Σ(coefficient × coordinate) = `rhs`. Supply units conversion and signs when mixing mm and degrees. Elimination uses fractions from the decimal representation of the parsed numbers. Prefer integer ratios to avoid prematurely rounded constraints. Rigid transforms use floating point. Design mobility equals joint count minus relation matrix `rank`. The non-pivots in `free_joints` are one possible input set. Other independent joints may also drive the system. `driven_rank` includes drive rows. `remaining_dof` is residual mobility after applying drives. Travel bounds are sample checks and leave the equality rank unchanged.

## 诊断 / Diagnostics

| Code | 含义 / Meaning |
| --- | --- |
| `DOF_MISMATCH` | 驱动前自由度与要求不符 / Mobility differs from the requested value |
| `REDUNDANT_RELATION` | 该行已由其他关系确定 / Dependent, consistent equation |
| `INCONSISTENT_RELATION` | 增广秩超出系数秩，无解 / Augmented rank exceeds rank, no solution |
| `UNDERDRIVEN` | 驱动后仍有自由坐标 / Some coordinates remain free |
| `OVERDRIVEN` | 一个驱动已由其他方程确定 / A drive depends on other equations |
| `DRIVE_CONFLICT` | 指定采样帧中驱动不相容 / Incompatible commands at the listed samples |
| `LIMIT` | 指令或从动坐标越限 / Driven or dependent coordinate outside its bounds |

驱动为等长数组，同一下标为同一帧。关系行和帧下标从 0 起。无驱动时仅在坐标全部确定时计算单帧。无解或欠驱动时整个 `frames` 为空。其他问题可能仍返回位姿供排查，使用前必须检查 `issues`。帧内的 `poses` 按节点给出世界坐标的 [原点, 三列基向量]。支持 1–64 个节点、至多 128 个关系、每驱动 1–128 帧，标量绝对值上限为 10⁷。关节轴模长须大于 10⁻¹⁰，基向量须构成右手正交单位系，校核容差 10⁻¹⁰。

Drives are equal-length arrays synchronized by zero-based sample index. Relation indices also start at zero. With no commands, a fully constrained model produces one frame. Inconsistent or underdriven systems return an empty `frames` list. Other issues can preserve diagnostic poses, so check `issues` before use. Each frame maps node IDs in `poses` to [origin, three basis columns] in world coordinates. Supply 1–64 nodes, up to 128 relations and 1–128 samples per driver. Scalar magnitude is limited to 10⁷, joint axis length must exceed 10⁻¹⁰, and basis vectors must be right-handed and orthonormal within 10⁻¹⁰.

结论仅适用于指定刚体树和线性关节关系。未求解任意空间闭环、间隙回差、弹性、受力或连续轨迹。干涉、装入路径与实际可用行程需分别检查。

Results cover the declared rigid tree and affine joint equations. General spatial loop closure, backlash, flexibility, forces and continuous paths remain outside this model. Check interference, insertion paths and actual travel separately.
