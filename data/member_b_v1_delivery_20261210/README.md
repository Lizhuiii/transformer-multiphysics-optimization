# 成员 B：V1 主线交付数据（2026-12-10）

本目录只保存**单向二维固定损耗 V1 原算结果**的轻量交付表。未开启 Picard 迭代，未混入铜电阻温度反馈投影或任何 `ASSUMED` 反馈迭代预估列。

> `COURSE_EM_LOSS50_ASSUMED_V1` 是课程损耗模型版本名，不表示本目录包含温度反馈估算。

## 输入与计算口径

- 电磁热源：`results/member_a_remaining114_v1/`（Member A remaining-114 交接包）。
- 模型版本：`COURSE_EM_LOSS50_ASSUMED_V1`；数据来源：`DECLARED_COURSE_MODEL_ESTIMATE`。
- 热场条件：`data/thermal_test_conditions.json`；环境温度 20 °C；固定热导率与对流系数；关闭辐射和温度反馈。
- 求解器：`code/run_pilot6_thermal.py`，二维稳态有限体积法，细网格最大步长 2 mm。
- 原始输出：`results/thermal_member_a_batch114_v1/`。大体积逐样本 NPZ/PNG 保留在本地，不进入 Git。
- 全部 114 组 `acceptance_status = PASS`；中/细网格最高温升差最大 0.0580%，能量相对不平衡最大 4.2e-12。

## 文件

| 文件 | 行数 | 内容 |
|---|---:|---|
| `v1_max_temperature_labels_114.csv` | 114 | 最高温升标签及 C 同学 V1 接口核对字段 |
| `v1_mean_temperatures_oneway_fixed_loss_114.csv` | 114 | 绕组、铁心与固体平均温度，**全部来自单向固定损耗 V1 原算结果，非反馈迭代结果** |
| `v1_energy_mesh_verification_114.csv` | 114 | 网格收敛差、能量守恒误差、线性残差与 PASS 状态 |
| `v1_run_manifest_114.csv` | 114 | 逐样本输入、运行清单、求解器 SHA-256 与校验文件引用 |

## 字段口径

### 最高温升标签表

- C 接口别名字段：`valid`、`P_total`、`T_max`、`delta_T_max`。
- `valid = 1` 仅表示数值计算与验收通过，不表示物理验证通过或正式训练标签已放行。
- `P_total = Q_loaded_W = P_core_loaded_W + P_cu_loaded_W`，单位为 W，仅包含二维模型实际加载的固定热源；不包含另行记录的端部未映射铜损。
- `T_max = conditional_T_max_C = 20 + max_rise_K`，单位为 °C；`delta_T_max = max_rise_K`，单位为 K。
- `h_conv_W_m2K` 为样本固定对流系数。

### V1 均温表

- `winding_mean_rise_K`：二维绕组区域面积加权平均温升；本模型轴向深度一致，等效于体积加权。
- `T_winding_mean_C = 20 + winding_mean_rise_K`。
- `core_mean_rise_K`、`T_core_mean_C`：铁心区域平均温升及对应摄氏温度。
- `solid_mean_rise_K`：求解域固体区域平均温升。
- `result_kind = ONEWAY_FIXED_LOSS_V1_ORIGINAL`，明确区别于补充分析中的反馈投影。

### 核验与运行清单

- `medium_fine_max_rise_delta_pct`：4 mm / 2 mm 网格最高温升相对差，判据为不超过 1%。
- `energy_relative_error`：加载热量与表面对流输出热量的相对不平衡。
- `v1_run_manifest_114.csv` 中每行均引用：
  `results/thermal_member_a_batch114_v1/output_checksums_sha256.txt`，以及该样本的 `run_manifest.json` 和输入 JSON 路径。

## 使用限制与补充分析边界

- 所有样本保留 `usable_for_physical_temperature_prediction = false`、`physical_validation_passed = false`、`complete_training_label_available = false`。
- 标签表供 C 同学核对 V1 数据接口，不改变 C 的正式 real-data 准入规则。
- 温度反馈补充分析单独保存在 `data/member_b_feedback_sensitivity_20261210/`，**不作为 V1 主线交付条件**。
