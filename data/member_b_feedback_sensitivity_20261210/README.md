# 成员 B：温度反馈补充分析（2026-12-10）

**本目录仅作温度反馈补充分析，不作为 V1 主线交付条件。** 纯单向二维固定损耗 V1 原算结果统一保存在 `data/member_b_v1_delivery_20261210/`。

本目录中的投影与 Picard 试算使用假定的铜电阻温度系数，未经 A 确认，也未通过物理实验验证，不得表述为已完成双向耦合。

## 文件

| 文件 | 内容 |
|---|---|
| `temperature_loss_feedback.csv` | 114 行逐样本反馈估算：V1 温度与损耗，以及假定 alpha 下的铜损投影和温升变化估算 |
| `picard_copper_only_sensitivity.csv` | 3 个代表样本（LHS006、LHS019、LHS016）的“仅铜电阻温度反馈”Picard 敏感性试算 |

原 `data/member_b_thermal_feedback_20261210/` 混合目录已停用；重复的综合分析表由 V1 主线标签表、均温表和核验表取代，不再保留第二份。

## 与 V1 主线的关系

- V1 原算绕组/铁心均温以 `data/member_b_v1_delivery_20261210/v1_mean_temperatures_oneway_fixed_loss_114.csv` 为准。
- 本目录的 `T_winding_mean_C`、`T_core_mean_C` 是相同 V1 原算温度的反馈接口副本，不是反馈迭代结果。
- 只有列名含 `ASSUMED` 的投影，以及 `picard_copper_only_sensitivity.csv` 中的试算结果属于反馈补充分析。
- 热源版本仍为 `COURSE_EM_LOSS50_ASSUMED_V1`；主线交付本身未开启 Picard 迭代。

## 请 A 确认或回传

1. 铜电阻温度系数 `alpha_Cu`（20 °C 参考）取值，以及是否同意用 `T_winding_mean_C` 做集中参数反馈。
2. 铁损温度修正模型或系数（若有）及适用温度范围；当前 V1 固定铁损，未做铁损温度外推。
3. 回传每个样本在代表温度下的 `P_core(T)`、`P_cu(T)` 表，或提供可调用的温度相关电磁回算接口。
4. 热物性 `k_core`、`k_winding`、`k_window`、`h_conv` 是否随温度变化；若变化，请给出关系式。

## 假定估算结论

- 假定 `alpha_Cu = 3.93e-3 1/K` 时，114 组铜损投影增量最大 0.0122 W，对应温升变化最大 0.011 K。
- 三个代表样本的 Picard 试算均在 1–2 次迭代内收敛；LHS006 绕组平均温升 +0.027 K、最高温升 +0.006 K。
- 该结果仅说明铜电阻反馈不是本轮收敛瓶颈；真正缺少的是铁损温度修正与 A 的温度回算接口。

## 重要标记

- `alpha_Cu_assumed_per_K`、`P_cu_active_projected_ASSUMED_W`、`delta_P_cu_ASSUMED_W`、`delta_T_estimate_ASSUMED_K` 均为假定估算。
- 反馈表状态为 `ASSUMED_PENDING_MEMBER_A_CONFIRMATION`。
- Picard 试算状态为 `ASSUMED_RESISTANCE_FEEDBACK_ONLY_NOT_VALIDATED`，且 `core_loss_temperature_correction_included = false`。
