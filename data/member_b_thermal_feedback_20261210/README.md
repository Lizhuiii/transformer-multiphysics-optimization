# 成员 B → 成员 A：温度/损耗反馈汇总（2026-12-10）

本目录是 B 侧 114 组单向热场的温度反馈导出，用于启动下一轮温度相关电磁回算（Picard 耦合）。
所有结果仍为 `COURSE_EM_LOSS50_ASSUMED_V1` 课程模型假设下的数值结果，未通过物理实验验证。

## 文件

| 文件 | 内容 |
|---|---|
| `temperature_loss_feedback.csv` | 114 行逐样本反馈表：设计变量、损耗拆分、最高温升、绕组/铁心代表温度及假定 alpha 下的铜损投影 |
| `picard_copper_only_sensitivity.csv` | 3 个代表样本（最热 LHS006、中位 LHS019、最冷 LHS016）的“仅铜电阻温度反馈”Picard 试算 |
| `analysis_summary.csv` | 合并设计变量与温升指标的轻量分析表（供论文统计与 B 侧复核） |

## B 本轮已提供

- 114 组 2 mm 细网格单向稳态热场，`acceptance_status` 全部 PASS，中/细网格差均小于 1%。
- `T_winding_mean_C`：绕组块面积加权平均温度，作为铜电阻温度反馈的代表温度。
- `T_core_mean_C`：铁心体积加权平均温度，作为铁损温度修正的代表温度。
- `max_rise_K` / `conditional_T_max_C`：全域最高条件温升与条件最高温度（环境 20 °C）。
- `P_core_MODEL_ESTIMATE_W`、`P_cu_active_W`、`P_cu_full_W`、`P_cu_end_unmapped_W`：与热场源一致的分项损耗。

## 请 A 确认或回传（B 的卡点）

1. 铜电阻温度系数 `alpha_Cu`（20 °C 参考）取值，以及是否同意用 `T_winding_mean_C` 做集中参数反馈。
2. 铁损温度修正模型或系数（若有）及适用温度范围；当前 B 侧固定铁损，未做任何铁损温度外推。
3. 回传方式二选一：
   - 直接给出每个样本在 `T_core_mean_C` / `T_winding_mean_C` 下的 `P_core(T)`、`P_cu(T)` 表；或
   - 提供可由 B 调用的温度相关电磁回算接口（含输入输出字段与版本号）。
4. 热物性 `k_core`、`k_winding`、`k_window`、`h_conv` 是否随温度变化；若变化，请给出关系式。

## B 侧本地估算（alpha = 3.93e-3 1/K，仅为假定）

- 114 组逐样本铜损投影增量最大 `0.0122 W`，对应温升变化最大 `0.011 K`（占 Q 不足 0.06%）。
- 代表样本 Picard 试算 1–2 次迭代收敛：LHS006 绕组平均温升 +0.027 K、最高温升 +0.006 K。
- 结论：**铜电阻温度反馈不是收敛瓶颈**；真正缺的是铁损温度修正与 A 的温度回算接口。
  在上述接口到位前，论文第 2、4、5 章统一按单向稳态耦合表述。

## 重要标记

- `alpha_Cu_assumed_per_K`、`P_cu_active_projected_ASSUMED_W`、`delta_P_cu_ASSUMED_W`、
  `delta_T_estimate_ASSUMED_K` 均为**假定估算**，状态列写作
  `ASSUMED_PENDING_MEMBER_A_CONFIRMATION`，不得当作已确认物理参数。
- 全部样本继续保留 `usable_for_physical_temperature_prediction = false`、
  `physical_validation_passed = false`、`complete_training_label_available = false`。
- `picard_copper_only_sensitivity.csv` 的 `status` 为
  `ASSUMED_RESISTANCE_FEEDBACK_ONLY_NOT_VALIDATED`，且 `core_loss_temperature_correction_included = false`。
