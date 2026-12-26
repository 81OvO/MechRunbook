# 空间角域、带件路径与装入顺序 · Spatial clearance and installation

在项目根目录运行。所有例子均为合成数据。Run from the repository root on synthetic data.

~~~sh
python -B -m mechrunbook sweep tools
python -B -m mechrunbook sweep review examples/sweep/transfer.json
python -B -m mechrunbook sweep review examples/sweep/collision.json
python -B -m mechrunbook sweep review examples/sweep/domain.json
python -B -m mechrunbook sweep review examples/sweep/blocked.json
python -B -m mechrunbook sweep review examples/sweep/install.json
~~~

| 输入 · Input | 预期 · Expected | 核对重点 · What to inspect |
|---|---|---|
| [high_stop](high_stop.json) | FAIL | 初案障碍中心高 150 mm，俯仰 −20° 仍相交。Initial 150 mm obstacle center hits the carton. |
| [collision](collision.json) | FAIL | 改至 142 mm，俯仰为零。起点、中点和终点均清，但中途相撞。At zero pitch the revised obstacle still blocks a quarter turn between clear samples. |
| [transfer](transfer.json) | PASS | 同一修订，俯仰 −20°，两向分离。Same revision at −20° pitch clears both ways. |
| [domain](domain.json) | PASS | 只查三件臂体和地面。Three bodies and floor only. |
| [blocked](blocked.json) | FAIL | 终态分离，直推撞墙。A thin wall blocks the approach despite a clear final pose. |
| [install](install.json) | PASS | 预装组侧向绕开。The rigid group takes a detour. |

## 如何使用

1. 从[角域例](domain.json)开始。每一级先按父坐标中的 offset_mm 平移，再绕局部单位轴 axis 右手转动。frame 0 为世界系，第 i 轴之后为 frame i。center_mm 和完整边长 size_mm 均在所在系，姿态随坐标系。实体长方体填 box，保守外包填 envelope。先独立核实外包是否包含全部几何。各体 ID 唯一。
2. 选择 scope。self 查所有臂体对，floor 查所有所列臂体和工件到水平地面，station 查外物与臂体，payload 查工件与全部臂体和已列工位。固定工位之间不互查。domain 对给定的单一装夹状态覆盖 limits_deg 的笛卡尔积。path 只覆盖 path_deg 中连续节点之间的有符号直线角插值，完全按照数字方向经过零点。可用 bidirectional 反向验证相同几何和负载。路径顶点、段号从 0 起，关节号从 1 起。
3. 每段必须给一个 states 项。无工件用 none，有工件在 held 和 docks 中选。docks 为工件中心的世界坐标，工件在工位平行于世界轴。换装时核对八角占据位置，相差超过 1e−6 mm 即阻断。该检查只证明长方体包络切换连续，不验证抓手、力闭合或非对称件朝向。
4. seats 限定有序对象对、局部面和状态。较早坐标系在前，同系按配对生成顺序，工位在臂体之前，同系工件最后。面为 +x、-x 等。两外法线须近似相反，单位向量残差加角变化界不超过 0.001。仅当整段各角点不越过指定支承面时免除该对的正间隙要求，数值容差 1e−7 mm。拒绝任意对象忽略表。
5. 先核 scope、status 和 verified_segments，再看 first_block、witness 和 prefix_deg。prefix_deg 为最后一个已证明前缀的末端。若连起点都未能证明则可能为空。fraction 是当前段已覆盖比例。FAIL 可来自较晚的实体相交证据或越限。首个阻断区间可早于相交位置。UNVERIFIED 包括包络重叠、不足以证明分离和预算用尽，均须阻断。不能把投影间隙当成精确最短距离。
6. install 按零件最终的世界坐标定义轴对齐盒。installed 给出已就位件。每步 group 同步沿 offsets_mm 平移至零，各件须恰好出现一次。每段与所有已装件做连续区间求交，另验所有终态对。初始位置之前的路径、组内预装、工具及公差另验。贴合或外包交叠保持待验。

## Contract and method

Use `from mechrunbook.sweep import review` and call `review(data)` on a decoded example. Units are mm and degrees. Each serial stage translates in its parent frame and rotates by the right-hand rule about its local unit axis. Frames are numbered 0 (world) through the joint count. Define every local full-size box with a unique ID. Use `box` only for actual rectangular solids. Validate containment separately for every `envelope`.

State the scope explicitly. `self` checks all body pairs, `floor` checks listed bodies and load against the horizontal floor, `station` checks fixed objects against bodies, and `payload` checks the load against bodies and all stations. Station pairs are outside scope. A domain is the product of independent joint limits at a single state. A path interpolates signed degrees linearly with one state per segment, optionally checked in reverse. Use `none` without a payload. Otherwise select `held` or a named world-aligned dock on each segment. Switching requires coincident corner sets within 1e−6 mm. Occupancy alone cannot verify orientation of an asymmetric part or a physical grasp.

At the midpoint, the separating-axis test compares projected gaps to clearance plus numerical padding and an upper bound on point travel. In the earlier frame, each relative joint contributes its half-angle span in radians times a reach bound from its pivot. Common upstream motion cancels. For domains, axial projections also use the sum of possible tilts between local Z directions. Unproved cells subdivide. A declared seat names the earlier box first, then the moving box, exact local faces such as +z and -z, and one state. Opposing normal residual plus the angular bound cannot exceed 0.001. For a path, each corner's endpoint heights minus a second-derivative interpolation bound must clear the support plane within 1e−7 mm. This never authorizes penetration beyond the numerical tolerance.

Read `scope` before using any PASS. On interruption `prefix_deg` ends the proven part of the reported zero-based segment. It may be null. The first unresolved bracket can precede a later exact collision witness or a joint limit. A negative projected gap for boxes is an overlap test, not a distance measurement. UNVERIFIED always blocks progression, including overlap of enclosing geometry or exhaustion of the global interval budget. Maximum subdivision depth is 24 for paths and 52 for domains. This offline nominal check provides no braking margin, live CAD monitoring, machine control or safety approval.

Installation uses world-axis-aligned boxes in final position. List initial parts in `installed`. Translate each subsequent rigid group through relative waypoints ending at zero. The slab test intersects the translation interval with the Minkowski box of each previously installed obstacle. The final pair check is independent. Touching or overlapping envelopes remain unresolved. Preassembly inside a group, travel before the first waypoint, tools and tolerances require other evidence.
