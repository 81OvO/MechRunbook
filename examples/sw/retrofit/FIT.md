# STEP 电机的安装基准与轴形识别

`fit.py` 离线分析一个闭合实体，按实际几何生成两个独立的 STEP 实体和一份特征记录。它不会启动 CAD 宿主或修改输入文件。使用经过授权的模型，并在交付时保留原作者和许可说明。

## 运行

在仓库根目录执行。将 `input.step` 换成外部模型路径，`work/fit-01` 须为新目录。示例使用 Python 3.12 和隔离的虚拟环境。

~~~powershell
python -m venv work/fit-env
work/fit-env/Scripts/python.exe -m pip install cadquery-ocp-novtk==8.0.1.1.0
work/fit-env/Scripts/python.exe -B examples/sw/retrofit/fit.py input.step work/fit-01
work/fit-env/Scripts/python.exe -B examples/sw/retrofit/fit.py --verify input.step work/fit-01
work/fit-env/Scripts/python.exe -B examples/sw/retrofit/test_fit.py -v
~~~

匹配和复核成功返回 0。拒绝时返回非零并给出原因。复核只读，需使用相同的几何内核版本和原始记录。重新导出 STEP 可能改变头部时间戳。复核会从源件重新切分，分别检查两件的相交体积、总体积、包围盒及已交付文件的摘要，无需重现导出时间戳。

几何接口采用 [cadquery-ocp-novtk](https://pypi.org/project/cadquery-ocp-novtk/8.0.1.1.0/)（Apache-2.0）和 [Open CASCADE Technology](https://dev.opencascade.org/resources/licensing)（LGPL-2.1 及 OCCT 例外）。依赖需另装。合成测试临时构建独立的解析实体，不需要案例模型。

## 判据和输出

1. 检查单一正体积实体，在平面上寻找与圆柱孔壁实际共边的完整圆孔。四孔应等径、等深，六条孔心距离需构成正方形。安装面只允许外周、中心止口和四个孔口。
2. 以孔心平均点作原点，安装面外法向作 +Z。识别同轴的圆形定位凸台与伸出轴。唯一轴扁位的外法向决定 +X，+Y 服从右手系。孔阵列需与此坐标系对齐。判定不依赖输入文件名、零件名或固定面序号。
3. 在凸台前端与轴根重合的平面分割原实体，将静止部分写为 `housing.step`，外露轴写为 `rotor.step`。以圆缺面积复算扁轴体积。若分割不守恒、输出实体不唯一或重读的几何不符，拒绝交付。几何距离容差为 0.00001 mm，轴线平行检查用 0.0000001 rad。体积守恒和相交体积的相对容差为 1e-8，扁轴解析体积为 1e-7。
4. `fit.json` 中的几何尺寸均为 mm，体积为 mm³。`origin`、`z_axis`、`x_axis` 位于原输入坐标系。`faces` 为这次读入时的面遍历编号，起点为 1，仅供定位排查。

| 字段 | 含义 |
| --- | --- |
| `half_width`、`half_height`、`body_depth` | 对齐后相对原点的 X、Y 最大绝对伸出量及 −Z 方向的最大距离 |
| `holes_xy`、`hole_pitch`、`hole_radius`、`hole_depth` | 对齐后的孔心 XY 对、相邻孔距、孔半径和圆柱孔壁轴向长度 |
| `boss_radius`、`boss_height` | 定位凸台半径及相对安装面的伸出量 |
| `shaft_radius`、`shaft_start`、`shaft_end` | 轴半径和轴根、轴尖的 Z 坐标 |
| `shaft_flat_x`、`shaft_flat_start` | 扁位的 X 坐标和扁位起点的 Z 坐标。扁位延伸至轴尖 |
| `*_sha256`、`*_volume_mm3`、`*_faces` | 源件、静止体和外露轴的文件摘要、体积和面数 |

支持范围为完整解析圆孔、单凸台、单扁位且安装面与轮廓符合上述条件的简化电机。对于分段孔边、多实体装配、双端可用接口、无扁位或不共轴的零件，请另行匹配。单实体分割只描述外露部分的运动，无法推断壳内转子惯量、轴承间隙、螺纹或额定性能。安装座与联轴器还需通过装配入口的尺寸范围、配合和干涉检查。
