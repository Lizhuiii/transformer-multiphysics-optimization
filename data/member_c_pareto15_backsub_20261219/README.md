# 成员 C：Pareto15 代表解完整回代误差交付（2026-12-19）

本目录汇总成员 A 的电磁损耗回代、成员 B 的二维稳态热场回代与成员 C 的代理预测，给出 15 个代表优化解（`P_REP01`–`P_REP15`）的完整回代误差表和支配关系核对结果。

## 输入与口径

- 合同：`COURSE_EMTHERMAL_2D_ONEWAY_V1`；数值协议：`EM_FINE_THERMAL2MM_CENTROID_CEIL_V1`；网格取整：`frozen_no_epsilon`。
- 单向固定损耗（`temperature_feedback_enabled = false`），无辐射，环境温度 20 °C，15 组 `h_conv = 10 W/(m²·K)`。
- 代理预测：`data/member_c_v1_delivery_20261218/pareto_representative_predictions.csv`。
- A 侧电磁回代总损耗：`data/member_a_pareto15_delivery_20261218/power_handoff.csv` 的 `P_total_model_W`（含端部铜损）。
- B 侧热场回代最高温升：`data/member_b_pareto15_v1_delivery/v1_pareto15_summary.csv` 的 `max_rise_K`（15/15 `acceptance_status = PASS`）。
- 代理优化效率参数：`data/member_c_v1_delivery_20261218/optimize_summary.json`（6480 次评估，搜索耗时 6.7249 s）。
- 所有功率恒等式、A/B 表间一致性、输入文件 SHA-256 见 `input_consistency.json`。A/B 两份表逐 ID 一致，`P_total_model_W` 与 `P_loaded_2d_W` 在 A/B 间最大绝对差为 0 W；功率恒等式残差约 `1.4e-14 W`。

## 文件

| 文件 | 行数/内容 |
|---|---:|
| `pareto15_truth.csv` | 15 | 供 `optimize.py verify` 使用的合并真值表（A 总损耗 + B 最高温升），附功率分解字段 |
| `backsub_comparison.csv` | 15 | 15 组完整回代误差表：总损耗和最高温升的预测值、回代值、相对误差 |
| `backsub_report.json` | — | 汇总结论：MAPE、MaxRE、RMSE、R² 及优化效率对比 |
| `dominance_check.json` | — | 回代后 15 个代表点的非支配关系与排序保持检查 |
| `input_consistency.json` | — | 样本 ID、功率恒等式、验收状态与输入文件哈希 |
| 生成脚本 | — | `code/build_pareto15_backsub_delivery.py` |
| 图 7-2 | — | `figures/fig_07_02_backsub_errors.png` |

## 结果摘要

以 A 的回代总损耗和 B 的回代最高温升为真值：

| 目标量 | $R^2$ | RMSE | MAPE / % | MaxRE / % |
|:---|---:|---:|---:|---:|
| $P_{\mathrm{total,model}}$ / W | 0.9637 | 0.860 | **0.877** | **2.048** |
| $\Delta T_{\mathrm{cross\_section}}$ / K | 0.5224 | 1.069 | **2.774** | **3.907** |

总损耗的 15 点平均绝对相对误差为 0.877%，最大 2.048%；截面最高温升的 MAPE 为 2.774%，最大 3.907%。最高温升的 $R^2$ 偏低是因为 15 个代表点位于 Pareto 前沿，其真值仅跨越 33.74–38.39 K（4.645 K），并非预测趋势失效：预测与真值的 Spearman 秩相关为 1.0。温升预测在这 15 个点上整体低于实算（平均约 1.0 K，相对偏差 1.9%–3.9%），使用绝对温度判据时应考虑该偏差。

完整 15 行误差表见 `backsub_comparison.csv`；其中总损耗最大相对误差出现在 `P_REP15`（2.048%），最高温升最大相对误差出现在 `P_REP03`（3.907%）。

搜索阶段效率（不包含 120 组离线样本生成）：6480 次代理评估的 NSGA-II 搜索耗时 6.7249 s；若每次电磁—热耦合有限元按 120 s 估算，直接评估约需 $7.776\times10^5$ s，搜索阶段约快 $1.16\times10^5$ 倍。该比值只用于搜索阶段的预算对比，不能当作端到端总成本优势。

## 回代后的支配关系

- 15 个代表点在回代后的实际目标仍**全部相互非支配**（15/15），没有代表点被另一个代表点支配。
- 按样本编号排列，实际总损耗严格递增、实际最高温升严格递减；预测值与实际值的 Spearman 秩相关对两个目标均为 1.0，前沿的损耗—温升权衡顺序保持不变。
- 该检查只在 15 个代表点之间、按实际回代目标进行。114 组训练池的 `h_conv` 是变化的，跨 `h_conv` 情景比较不构成有效的支配判据，因此未将其作为回代后支配检查的对照集。

## 边界

- 15 个代表点是优化前沿上的抽样，**不是独立随机测试集**；本表误差不能替代 `surrogate_metrics.csv` 中 17 组盲测的泛化指标，也不是物理实验误差。
- 真值来自课程假设模型 `COURSE_EMTHERMAL_2D_ONEWAY_V1`（`DECLARED_COURSE_MODEL_ESTIMATE`），`physical_validation_passed = false`；温度反馈关闭。
- 本交付连接已提交的 A/B 轻量汇总表，不重建原始 FEMM 场，也不重新计算原始 ZIP/NPZ 字节哈希；原始温度场的独立核对见 B 侧交付说明。
- `valid = 1` 只表示数值计算与验收通过，不表示实验验证通过或正式训练标签放行。

## 复现

```bash
python code/build_pareto15_backsub_delivery.py
```

图 7-2 由 `code/plot_member_c.py` 的 `plot_pareto_and_backsub()` 生成；调用时 `opt-dir` 需同时包含 `pareto_points.csv`、`pareto_representative_predictions.csv`、`backsub_comparison.csv` 与 `backsub_report.json`。按上述方式生成的 `figures/fig_07_02_backsub_errors.png` 与本章图 7-2 一致。
