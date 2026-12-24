# 梁模型与校验 · Beam model and checks

## 输入 · Inputs

所有字段必填，按[示例](cantilever.json)拼写，拒绝多余字段、重复键、布尔数值、非有限值及浮点下溢。以下范围是数值接口边界，仍需判断几何、工况和线性假设是否合理。

All fields are required as written in the [example](cantilever.json). Extra fields, duplicate JSON keys, booleans for numbers, nonfinite values and floating-point underflow are rejected. These numerical bounds do not establish physical validity.

| 字段 / Field | 范围与含义 / Meaning and range |
| --- | --- |
| `schema`, `model`, `boundary` | 整数 / Integer `1`, `cantilever_rect_z`, `clamped_z0` |
| `length_mm`, `width_x_mm`, `height_y_mm` | L, b, h ∈ [0.01, 10⁶] mm |
| `material.E_MPa` | 杨氏模量 / Young's modulus ∈ [0.001, 10⁷] MPa |
| `material.density_kg_m3` | 密度 / Density ∈ [0.01, 10⁶] kg/m³ |
| `material.nu` | 泊松比 / Poisson ratio ∈ (−1, 0.5). 梁弯曲仅记录 / Metadata only |
| `tip_force_N.x`, `tip_force_N.y` | 静力分量 / Static components. At least one nonzero. Each magnitude either 0 or [10⁻⁸, 10¹²] N |
| `compression_N` | 沿 −Z 的保守轴压幅值 / Conservative compressive load along −Z ∈ [10⁻⁸, 10¹²] N |
| `elements` | 细网格偶数 / Even integer 8–64. 粗网格减半 / Half as many coarse elements |

## 单元与单位 · Elements and units

两向各使用三次 Hermite 插值的 Euler–Bernoulli 梁单元。令 s = z/L，每节点自由度为横移 u 和 du/ds。将各单元的弯曲刚度、一致质量和单位压缩几何刚度装配到共享节点，并消去根部横移和斜率。仅对相同单元数复用无量纲求解结果。自由端横力、空载模态、轴压屈曲分开求解。

Each bending plane uses cubic Hermite Euler–Bernoulli elements. With s = z/L, each node carries u and du/ds. Assemble elastic stiffness K, consistent mass M and unit geometric stiffness G at shared nodes. Eliminate both fixed-root DOFs. Only dimensionless solutions for the same mesh are cached. For shape functions N, the reference operators integrate N″ᵀN″, NᵀN and N′ᵀN′ respectively over s. The three cases are independent.

- A = b h, Iₓ = b h³ / 12, Iᵧ = h b³ / 12. X 向位移使用 Iᵧ，Y 向使用 Iₓ。 / Use Iᵧ for X displacement and Iₓ for Y.
- K u = f. 单位端力解乘 F L³/(EI) 得 mm。斜率除以 L。按单元曲率恢复 σz = −E(x uₓ″ + y uᵧ″)，此处导数对 z。 / Scale the unit tip-load solution by F L³/(EI) for mm. Divide slopes by L. Recover signed stress from curvature with respect to z. Corner suffixes give X, Y signs in order, e.g. `pm` is (+b/2, −h/2). Tension is positive.
- K q = λ M q. 质量 m = ρ A L × 10⁻⁹ kg。 / With lengths in mm and E in MPa, m = ρ A L × 10⁻⁹ kg and frequency f = √(λ EI × 1000 / (L³ m)) / (2π) Hz.
- K q = μ G q. 临界轴压 / Critical compressive load P = μ EI/L² N. 系数 / Factor = P / `compression_N`.

用带状 Cholesky 分解 K = R Rᵀ。对 R⁻¹ W R⁻ᵀ 施加正交化幂迭代，W 取 M 或 G。前三个最大特征值的倒数是原问题前三阶特征值。按频率或临界载荷排序，阶次在各方向内编号。方截面重根可用 X、Y 正交基表示。

Factor K = R Rᵀ with banded Cholesky. Apply orthogonalized power iteration to R⁻¹ W R⁻ᵀ for W = M or G. The three largest eigenvalues invert to the lowest three of the original problem. Order within each plane, then sort the retained rows by frequency or critical load. X and Y are a valid basis for repeated roots on a square section. Omitted higher modes of one plane may precede a retained mode of the other.

## 解析对照与范围 · Checks and limits

独立参考采用 SI 单位。静力的端部挠度为 F L³/(3EI)，根部最大绝对正应力为 6L( |Fₓ|/b + |Fᵧ|/h ) / (bh)。本载荷下位移是三次多项式，两档网格静力解都应达到舍入精度。无预载频率与理想屈曲按各向各阶校核。

The SI reference computes tip deflection F L³/(3EI) and root peak stress 6L( |Fₓ|/b + |Fᵧ|/h ) / (bh). Both meshes represent the cubic static solution exactly up to rounding. Each plane and order also use the following references.

- fᵢ = βᵢ² √(EI/(ρ A)) / (2π L²), cos βᵢ cosh βᵢ = −1. β ≈ 1.87510407, 4.69409113, 7.85475744.
- Pᵢ = EI [(i − ½)π/L]², i = 1, 2, 3.

`relative_change` 和 `relative_error` 分别为粗细网格差、细网格与解析差的绝对值除以解析值绝对值。零参考的位移要求两档都严格为零。静力相对误差限 10⁻⁸，频率与屈曲 0.002。两档自由度方程残差的二范数与右端二范数之比不超过 10⁻⁷。

For `relative_change` and `relative_error`, divide the absolute mesh difference and fine-to-theory difference by the absolute reference, respectively. A zero reference needs exact zeros on both meshes. Limits are 10⁻⁸ for static response and 0.002 for frequency and buckling. Both meshes require free-DOF residuals of at most 10⁻⁷ relative to the right-hand side in Euclidean norm.

`warnings` 提醒复核短梁、过大变形或应变、达到首阶屈曲的参考轴压。告警不改变数值校验状态。输出的是理想梁解，未包含剪切柔度、转动惯量、轴向振动、扭转、夹持区局部效应、屈服、初始缺陷、非线性或安全系数判据。

Review warnings separately from numerical status. The ideal beam excludes shear flexibility, rotary inertia, axial vibration, torsion, local clamp stresses, yielding, imperfections, nonlinear behavior and design safety criteria.

| 告警 / Warning | 触发条件 / Trigger |
| --- | --- |
| `short_beam` | L / max(b, h) < 10 |
| `large_deflection` | 端部合挠度 / Resultant tip travel > 0.05 L |
| `high_nominal_strain` | 最大弯应力幅值 / Peak absolute stress > 0.01 E |
| `compression_reaches_buckling` | 参考轴压达到有限元或解析首阶值 / Reference thrust ≥ either numerical or analytical first load |
