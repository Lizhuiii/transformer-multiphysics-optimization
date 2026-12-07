# 统一计算与标签约定（课程模型版本 `COURSE_EM_LOSS50_ASSUMED_V1`）

> 整理人：成员 B ｜ 适用范围：成员 A（电磁/损耗）、成员 B（热场/耦合）、成员 C（代理模型/优化）

## 1. 耦合范围与迭代口径（单向 vs. 双向）

- **当前统一口径（单向稳态耦合）**：在 `COURSE_EM_LOSS50_ASSUMED_V1` 阶段，热场求解采用**固定电磁损耗、固定等效热导率、关闭温度反馈（`temperature_feedback_enabled = false`）**的单向稳态有限体积模型，不执行 Picard 温度-电阻双向松弛迭代。
- **若后续升级为双向耦合的触发条件**：仅当三人确认引入铜电阻率温度系数、铁损温度修正及热物性随温度变化关系，并由 A 提供对应温度下的电磁回算接口时，再由 B 在热场脚本中开启 Picard 迭代；未达成上述条件前，论文第 2、4、5 章统一按**单向稳态耦合（含声明假定）**表述，不再混写“已完成双向耦合”。

## 2. 温升目标与训练标签使用条件

- **核心输出指标**（均基于环境温度 `ambient_C = 20 °C`、外周对流 `h_conv_scenario_W_m2K`）：
  - `max_rise_K`：全域最高条件温升（K）
  - `solid_mean_rise_K`：实体域（铁心与绕组）体积加权平均温升（K）
  - `conditional_T_max_C`：`20 + max_rise_K`（°C）
- **数据使用条件（供成员 C 接入）**：
  - 所有五组结果中的 `usable_for_physical_temperature_prediction = false`、`physical_validation_passed = false`、`complete_training_label_available = false` **必须继续保留，不得改为 `true`**。
  - 上述标签表示：**未经过物理实验标定与三维样机实测验证**，但属于**同一课程假设（`COURSE_EM_LOSS50_ASSUMED_V1`）下数值自洽、能量守恒的成对损耗-温升结果**。成员 C 可据此接入代理模型训练与多目标优化代码框架，并在论文中明确标注为“课程模型假设下的数值代理研究”，不宣称物理实验验证通过。

## 3. 端部热处理与敏感性情景口径

- **主工况约定（`excluded_from_2d_cross_section_tracked_separately`）**：二维平面截面模型只包含 `z` 向有效直段绕组铜损（`P_cu_active_W`）和逐单元铁心损耗（`P_core_MODEL_ESTIMATE_W`）；绕组端部铜损（`P_cu_end_unmapped_W`）位于二维平面之外，**不注入二维主工况，在 `source_accounting` 与 `run_manifest.json` 中单独记账**。
- **敏感性情景说明（`endturn_sensitivity.csv`）**：将 `P_cu_end_unmapped_W` 折算并入二维绕组块的对照算例，仅用于定量评估端部功率规模对二维平面温升的**敏感性影响**（在 `S001–S005` 中温升差为 `+0.0035 K` 至 `+0.1469 K`），**不能称为真实三维设备温度的严格“上界”**。

## 4. 铁心热源映射与网格容差统一

- **铁心热源映射方式**：采用**三角形质心归箱（centroid-binning）**将 `fields/S00x_core_MODEL_ESTIMATE.npz` 中逐单元铁心损耗功率（`allocated_core_power_W`）守恒叠加至有限体积网格单元，严格保证离散加载总铁损 `P_core_loaded_W == P_core_MODEL_ESTIMATE_W`（相对误差 `< 3×10⁻¹²`）。
- **均匀铁损对照限制**：`core_distribution_sensitivity.csv` 中的均匀铁损算例（`core_mode = uniform`）仅作调试对照（其峰值温升比逐单元分布低 `1.67 K`～`2.07 K`），**不得用于替代热点分析**。
- **网格取整容差统一**：在 `code/thermal_core_and_copper_model_estimate.py` 与 `code/thermal_active_copper_test.py` 的 `aligned_axis` 函数中统一采用 `np.ceil((b - a) / max_step - 1e-12)`。经核对，该容差对 `S001–S005` 细网格单元数（`49664 / 32400 / 92820 / 56832 / 58588`）无改变，可防止后续 `LHS001+` 批量样本因坐标浮点尾差误多取一格。

## 5. 五组基准汇总与可复现信息

- **运行命令**：`python code/thermal_core_and_copper_model_estimate.py`
- **结果目录**：`results/thermal_core_copper_model_estimate_v1/`（含 `summary.csv` 与 `S001–S005` 子目录）

| 样本 | 细网格单元数 | 铁心损耗 (W) | 有效段铜损 (W) | 最高条件温升 (K) | 敏感性：均匀铁心 (K) | 敏感性：端部并入 (K) | 中细网格差 (%) |
|---|---:|---:|---:|---:|---:|---:|---:|
| S001 | 49664 | 92.098576 | 0.010950 | 51.699763 | 49.641310 | 51.713386 | 0.0264 |
| S002 | 32400 | 93.852678 | 0.065699 | 116.981689 | 114.913838 | 117.128573 | 0.0142 |
| S003 | 92820 | 76.837714 | 0.004562 | 17.619739 | 15.946608 | 17.623217 | 0.0395 |
| S004 | 56832 | 79.257937 | 0.026816 | 31.672859 | 29.642079 | 31.697899 | 0.0376 |
| S005 | 58588 | 103.865126 | 0.009012 | 30.111365 | 28.151981 | 30.118415 | 0.0315 |
