# 成员 A 电磁场任务清单
> 2026-11-17 核对更新：旧场解使用 RMS/峰值与半匝数混合约定，需按 v2 重算；S001～S005 数值是旧版本；第2章和第3章理论已修订，v2数值待重算。当前 M-19 片厚 0.635 mm，查得的约 0.36 mm 损耗候选参数不能直接使用。以 [激励与铁损核实记录](成员A_激励核对与铁损资料核实_20261117.md) 为最新技术状态。


**负责人：江玉婷**  
**角色：电磁场与损耗**  
**目标：完成二维简化变压器的电磁场有限元计算、涡流与损耗提取，并向 B、C 输出统一格式的样本数据。**

## 1. 当前状态

2026-11-12 已完成：

- FEMM 4.2 与 Python COM 调用链路可用。
- S001～S005 五组真实 FEMM 样本已写入 `data/fem_results.csv`。
- S001 粗、中、细三套网格已完成，结果在 `data/mesh_convergence.csv`。
- 第 3 章 Word 草稿已完成：`paper/sections/第3章_电磁场模型_江玉婷.docx`。
- 磁场、铜损、电流密度已可用；M-19 铁损系数尚未确认，`P_core`、`P_eddy`、`P_total` 暂为 `nan`，`valid = 0`。

当前唯一实质阻塞是 M-19 的 Steinmetz 系数 `k_h`、`alpha`、`k_e` 及适用频率范围。系数确认前，不把含 `nan` 的行交给 C 训练总损耗代理模型。

## 2. 你在项目中的位置

你的工作是把设计变量变成电磁场结果，再把结果交给下游：

```text
data/design_space.csv
        ↓
二维 FEMM 电磁场模型
        ↓
B_max, B_rms, P_cu, J_max
        ↓
B 做温度场与耦合    C 做代理模型与优化
```

铁损系数确认后再补 `P_core`、`P_eddy`、`P_total`，并把 `valid` 改为 1。

## 3. 本周交付物

| 交付物 | 内容 | 状态 |
|---|---|---|
| 几何与假设 | 二维模型草图、尺寸关系、M-19 材料、边界条件 | 已完成 |
| 单工况模型 | 50 Hz、1500 A-turns、副边开路 | 已完成 |
| 网格无关性 | 粗/中/细三套网格，对比 `B_max`、`B_rms`、`P_cu` | 已完成 |
| 首批样本 | S001～S005 设计变量及电磁结果 | 已完成 |
| 论文草稿 | 3.1 至 3.6 节，含公式、表格和 6 张图 | 已完成 |
| 铁损标定 | 补 `P_core`、`P_eddy`、`P_total`，置 `valid = 1` | 待系数 |

第一周结束时至少保留 1 张几何图、1 张磁力线图、1 张损耗密度图和 1 张网格无关性曲线。当前 6 张图都已生成在 `figures/`。

## 4. 模型约定

### 4.1 几何

采用单相双绕组变压器的二维壳式铁心模型：中间柱、左右旁柱、上下轭部，两个绕组套在中间柱上。

参数关系：

- `core_w`：中间柱宽度，设计变量。
- `window_h`：窗口高度，设计变量。
- `yoke_h = 0.6 × core_w`：轭部高度，派生量。
- `outer_limb_w = 0.6 × core_w`：旁柱宽度，派生量。
- `window_w = 1.0 × core_w`：窗口宽度，派生量。
- `winding_gap = 0.004 m`：主、副绕组之间的径向气隙，固定参数。
- `core_h = window_h + 2 × yoke_h`：铁心总高度，派生量。
- `stack_depth = 0.12 m`：二维模型的叠片深度，固定参数。

绕组高度取 `window_h - 2 × clearance`，`clearance = 0.010 m`。每个绕组的径向厚度由匝数、导线半径和填充系数估算，必须小于窗口宽度的一半。

### 4.2 材料与边界

| 区域 | 材料 | 说明 |
|---|---|---|
| 铁心 | FEMM 材料库 `M-19 Steel` | 使用库内非线性 B-H 曲线，不使用线性 `mu_r = 5000` |
| 绕组 | 铜 | `sigma = 5.8e7 S/m`，`rho = 1.72e-8 ohm·m` |
| 窗口与外部 | 空气 | 相对磁导率 1 |

外边界设置 `A_z = 0`，表示磁通平行于边界。二维平面模型使用 `stack_depth` 把二维结果换算为三维体积分。

线性 `mu_r = 5000` 会把 S001 的 `B_max` 推到约 26.7 T，结果不可用。必须保留 M-19 的非线性曲线。

### 4.3 激励

- 频率：50 Hz。
- 主、副绕组匝数相同。
- 主边施加额定安匝 `N I = 1500 A-turns`（RMS），即 `I = 1500 / turns`。
- 磁场求解时副边开路，副边电流为 0。这样主边单独建立铁心磁场，不会出现主副边磁通相互抵消。
- 铜损按额定负载下两个绕组的 `I^2 R` 独立估算，不依赖 FEMM 中的副边电流。
- 记录每个样本的 `J_max`，用于后续电流密度约束。
- 1500 A-turns 下 `B_max` 约 2.43～2.54 T，铁心已进入饱和段。为增强设计间差异，后续应补 600～900 A-turns 的对照样本。

最初让主副边同时通反向 5 A，磁通几乎抵消，`B_max` 只有约 0.006 T；该做法已废弃。

### 4.4 控制方程

涡流近似下，忽略位移电流：

```text
∇ × (μ⁻¹ ∇ × A) + jωσA = J_s
```

二维形式：

```text
-∇ · (μ⁻¹ ∇A_z) + jωσA_z = J_s,z
```

铜损：

```text
P_cu = 2 × I² × R_winding
```

铁心损耗用 Steinmetz 形式拆分磁滞项和涡流项：

```text
p_hyst = k_h f B^α
p_eddy = k_e f² B²
P_core = ∫Ω p_hyst dΩ · stack_depth
P_eddy = ∫Ω p_eddy dΩ · stack_depth
P_total = P_core + P_eddy + P_cu
```

这里的 `P_core` 专指磁滞损耗，`P_eddy` 专指铁心涡流损耗。`k_h`、`α`、`k_e` 必须来自 M-19 硅钢片数据表或老师提供的参数；没有数据时记录为“待标定”，不要凭空写一个精确值。

## 5. 运行顺序

所有命令都在仓库根目录执行。

### 5.1 单工况

```bash
python code/build_femm_model.py --sample-id S001 --mesh medium --figures --run
```

脚本通过 `femm.ActiveFEMM` COM 接口调用 FEMM。不要使用 `femm.exe lua-script=...` 的命令行写法，FEMM 4.2 会把 `lua-script=` 当成路径的一部分并报错。

输出在 `results/femm/S001/`：

- `model.lua`：完整建模脚本；
- `model.fem`、`model.ans`：FEMM 工程和求解结果；
- `fem_results.csv`：单行标准结果；
- `diagnostics.csv`：铁心体积、`B_max`、`B_rms`、`J_max` 和各绕组电路量；
- `export/`：`--figures` 生成的场采样和网格 CSV。

### 5.2 批量样本

```bash
python code/run_batch.py --mesh medium --keep-going
```

`--keep-going` 表示单个样本失败后继续跑其余样本。只重跑缺失样本时用：

```bash
python code/run_batch.py --mesh medium --skip-existing --keep-going
```

### 5.3 网格无关性

```bash
python code/mesh_convergence.py --sample-id S001
```

默认输出 `data/mesh_convergence.csv`。当前结果：

| 网格 | 单元数 | 节点数 | B_max (T) | B_rms (T) | P_cu (W) |
|---|---:|---:|---:|---:|---:|
| coarse | 14 825 | 7 555 | 2.4971 | 1.6200 | 90.80 |
| medium | 33 475 | 16 881 | 2.4911 | 1.6192 | 90.80 |
| fine | 101 800 | 51 042 | 2.4345 | 1.6184 | 90.80 |

中等网格相对细网格：`B_max` 偏差 2.27%，`B_rms` 偏差 0.05%，`P_cu` 偏差 0，满足 3% 判据。

### 5.4 出图

```bash
python code/plot_geometry.py
python code/plot_femm_fields.py --case results/femm/S001
python code/plot_mesh_convergence.py
```

### 5.5 铁损系数确认后

```bash
python code/run_batch.py --mesh medium --keep-going   --core-kh KH --core-alpha ALPHA --core-ke KE
```

三个系数必须同时给出。程序会把 `P_core`、`P_eddy`、`P_total` 写入结果表，并把 `valid` 置为 1。之后重跑网格无关性，确认铁损也满足 3% 判据。

## 6. 网格与验证

至少做三套网格：

| 网格 | 目的 | 判断 |
|---|---|---|
| 粗 | 快速检查几何和边界 | 磁力线闭合、无报错 |
| 中 | 批量样本默认网格 | `B_max`、`B_rms` 与细网格差小于 3% |
| 细 | 验证基准 | 场量和 `P_total` 变化小于 3% |

提交前至少做三项检查：

1. 铜损与 `I²R` 估算对照，误差应在合理范围内。
2. 所有损耗非负；铁损标定后检查 `P_total = P_core + P_eddy + P_cu`。
3. 同一组参数重复运行，结果差异应接近零。

### 关键网格设置

`mi_setblockprop` 的 `automesh` 参数必须为 `0`：

```lua
mi_setblockprop(material, 0, mesh_size, circuit, 0, group, turns)
```

若写成 `1`，FEMM 会忽略 `meshsize`，粗、中、细三套网格会生成相同模型，网格无关性检查失效。当前脚本已固定为 `0`，修改模型时不要改回 `1`。

## 7. 给 B、C 的交接格式

每完成一组样本，在 `data/fem_results.csv` 中写一行：

```text
sample_id, P_core, P_eddy, P_cu, P_total, B_max, T_max, T_avg, J_max, valid
```

你负责填写 `P_core`、`P_eddy`、`P_cu`、`P_total`、`B_max`、`J_max` 和 `valid`；`T_max`、`T_avg` 由 B 补。数据单位统一用 SI。

当前可供 C 使用的已验证字段为 `B_max`、`B_rms`、`P_cu`、`J_max`。铁损标定前不要把 `nan` 损耗作为训练标签。

达到以下节点就在群里通知：

- 第 1 行有效样本：通知 B 可以开始热场接口联调。
- 20 行有效样本：通知 C 可以开始代理模型基线。
- 60 行有效样本：可以开始第一轮 Pareto 优化。

## 8. 论文里你负责写的部分

第 3 章草稿已完成，路径为 `paper/sections/第3章_电磁场模型_江玉婷.docx`。包含：

- **3.1 几何与假设**：二维简化、尺寸关系、材料、边界条件。
- **3.2 电磁场模型**：控制方程、边界条件、激励和损耗计算。
- **3.3 网格与验证**：三套网格、收敛曲线、铜损对照和误差说明。
- **3.4 本章小结**：当前结果、模型局限和待标定项。
- **3.5 本章交付物与复现命令**：脚本、数据和命令。

写作时把每个公式、每张图和每个数据表都对应到 `code/`、`data/` 或 `figures/` 中的文件。

## 9. 完成标准

- [x] 二维几何能按参数重新生成。
- [x] 单工况模型能稳定收敛。
- [x] 三套网格的场量差异小于 3%。
- [x] 至少 5 组样本写入 CSV。
- [x] 至少 3 张图完成：几何/网格、磁力线或磁密、损耗密度。
- [x] 3.1 至 3.6 节有初稿。
- [ ] M-19 铁损系数确认，补齐 `P_core`、`P_eddy`、`P_total`，`valid = 1`。
- [ ] 在 GitHub Desktop 中提交并 push 本次结果。
