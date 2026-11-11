# 数据目录

本目录保存设计变量、有限元结果和 Pareto 解数据。

## 文件约定

`design_samples.csv`：

```text
sample_id, core_w, core_h, window_h, turns, wire_r, h_conv
```

`fem_results.csv`：

```text
sample_id, P_core, P_eddy, P_cu, P_total, T_max, T_avg, J_max, valid
```

`pareto_points.csv`：

```text
sample_id, x_1, x_2, x_3, x_4, x_5, P_total, delta_T_max, source
```

## 单位与质量要求

- 数据文件统一使用 SI 单位，正文展示时可以换算为 mm、kW 和 °C。
- 缺失或计算失败的样本用 `valid = 0` 标记，不直接删除。
- 训练、验证、测试集的划分索引必须单独保存，避免重复调参造成数据泄漏。
- 所有字段名、单位和样本编号以本文件为准，变更前先在组内确认。
- `data/raw/` 用于大型原始导出文件，不提交到 Git；清理后的 CSV 可以提交。

