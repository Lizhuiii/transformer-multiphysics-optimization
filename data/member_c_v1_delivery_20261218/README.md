# 成员 C：114 组 V1 课程数据集、代理训练与待回代 Pareto 解（2026-12-18）

依据冻结契约 `COURSE_EMTHERMAL_2D_ONEWAY_V1`（`data/course_model_oneway_v1/contract.json`）及 2026-12-14 功率核对表（`data/member_a_power_mapping_20261214/power_mapping_114.csv`）交付本轮成员 C 正式结果：

- `dataset.csv` / `split_indices.csv` / `sample_quality.csv` / `metadata.json`：114 组正式样本准入结果（排除 6 组开发 pilot 与 5 组工程基准），按 4 个结构变量分组 `80 / 17 / 17` 划分；`P_total` 使用 `P_total_model_W`（含端部铜损），`delta_T_max` 为二维截面最高温升。
- `surrogate_metrics.csv` / `test_predictions.csv`：Pure-Data MLP 与 Physics-Constrained MLP 在 17 组测试集上的误差对照。
- `pareto_backsub_designs.csv` / `pareto_representative_predictions.csv` / `optimize_summary.json`：固定 `h_conv = 10 W/(m^2*K)` 下 NSGA-II 抽取的 15 个代表优化解（`P_REP01`–`P_REP15`），供成员 A（FEMM 电磁与损耗）与成员 B（2 mm 热场）执行有限元—热场回代验证。

回代结果完成后，运行 `python code/optimize.py verify` 与 `code/plot_member_c.py` 即可生成最终回代误差表与图 7-2。

**2026-12-19 更新：** 15 组代表解的完整回代误差表、支配关系核对、图 7-2 与复现脚本已生成，见 [member_c_pareto15_backsub_20261219](../member_c_pareto15_backsub_20261219/README.md)。
