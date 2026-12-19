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

## 追溯与固定版本入口

| 项目 | 值 |
|---|---|
| 求解器仓库路径 | `code/run_pilot6_thermal.py` |
| 固定版本 commit | `184c386671e3c5df4ba89b6b07ea4a8f04f17779`（2026-12-10，提交说明：Add member-a remaining-114 handoff data pipeline, protect large files, batch-114 thermal results） |
| Windows 检出文件 SHA-256 | `f2d8c526f1c5ff77fa07bd6f0ff3468f1d0d427d034df77d39b59155e2dd30c1` |
| 仓库规范化 blob（LF）SHA-256 | `1a5877455b3f4112070b2297326d62a59813ae7c04490da05dae5d1378d75ce2` |

- 本地求解器实际 SHA-256 与 `results/thermal_member_a_batch114_v1/output_checksums_sha256.txt` 的 `run_pilot6_thermal.py` 条目、以及 `v1_run_manifest_114.csv` 全部 114 行 `solver_sha256` **100% 一致**（均为 `f2d8c526…30c1`）。
- commit `184c386` 是仓库中最后一次修改此文件的提交；Git blob 按 LF 存储，Windows 检出受 `* text=auto` 与 `core.autocrlf=true` 影响转为 CRLF，故检出文件哈希为 `f2d8c526…`、blob 哈希为 `1a587745…`；换行归一化后内容逐字节相同。
- 源码已随仓库固定版本提供，未重复打包进原始结果 ZIP/压缩包；核验时先按上述哈希取得固定版本求解器，再对照结果包内的 `output_checksums_sha256.txt`。

## 版本与协议对应关系

| 层级 | 标识 | 含义 |
|---|---|---|
| 电磁损耗版本字段 `course_model_version` | `COURSE_EM_LOSS50_ASSUMED_V1` | A 侧电磁模型的损耗口径版本（课程 50% 损耗假设），只说明热源来源，不描述热场协议。 |
| 课程 V1 主线 | 单向二维固定损耗 V1 | 组长确认的论文主线口径：单向热场、固定损耗、不开启 Picard 温度反馈。 |
| 冻结二维稳态数值协议 | `run_pilot6_thermal.py` 的 `model_revision` | 8/4/2 mm 网格；4/2 mm 最高温升差 ≤ 1%；能量守恒与线性残差检查；细网格 2 mm；单向固定热源，无温度反馈。 |

1. `COURSE_EM_LOSS50_ASSUMED_V1` 是输入侧版本字段，本目录 114 组与 `data/member_b_pareto15_v1_delivery/` 的 15 组使用同一口径。
2. 本目录全部结果属于课程 V1 主线，未混入任何温度反馈迭代；反馈补充分析另存于 `data/member_b_feedback_sensitivity_20261210/`。
3. 网格收敛、能量相对不平衡、线性残差与 PASS 状态均由冻结数值协议直接产生，见 `v1_energy_mesh_verification_114.csv`。
4. 三项未标定标记均为 `false`，表示尚未完成物理验证与正式标签放行，与协议版本无关。

## 使用限制与补充分析边界

- 所有样本保留 `usable_for_physical_temperature_prediction = false`、`physical_validation_passed = false`、`complete_training_label_available = false`。
- 标签表供 C 同学核对 V1 数据接口，不改变 C 的正式 real-data 准入规则。
- 温度反馈补充分析单独保存在 `data/member_b_feedback_sensitivity_20261210/`，**不作为 V1 主线交付条件**。
