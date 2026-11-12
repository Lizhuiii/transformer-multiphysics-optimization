# 数据目录

本目录保存设计变量、有限元结果和 Pareto 解数据。

## 文件约定

`design_space.csv`：5 个设计变量的上下界和单位。

```text
variable, lower, upper, unit, description
```

`fixed_parameters.csv`：频率、叠片深度、填充系数、安匝等固定假设。

`design_samples.csv`：

```text
sample_id, core_w, core_h, window_h, turns, wire_r, h_conv
```

其中 `core_w`、`window_h`、`turns`、`wire_r`、`h_conv` 是设计变量，`core_h` 是派生几何量，保留用于追溯。

`fem_results.csv`：

```text
sample_id, P_core, P_eddy, P_cu, P_total, B_max, T_max, T_avg, J_max, valid
```

字段口径：

- `P_core`：铁心磁滞损耗，W。
- `P_eddy`：铁心涡流损耗，W。
- `P_cu`：绕组铜损，W；当前由均匀化绕组的 `I²R` 估算。
- `P_total = P_core + P_eddy + P_cu`，W。
- `B_max`：铁心单元质心磁密幅值最大值，T。
- `J_max`：导线内最大电流密度，A/m²。
- `T_max`、`T_avg`：A 留空，由 B 的热场计算补齐，°C。
- `valid = 1` 仅表示电磁结果完整且铁损系数已标定；未标定时保留场量，但损耗列写 `nan`、`valid = 0`。

铁心损耗采用 Steinmetz 后处理：

```text
p_core = k_h f B^alpha
p_eddy = k_e f² B²
P_core = ∫ p_core dV,  P_eddy = ∫ p_eddy dV
```

`k_h`、`alpha`、`k_e` 必须来自所用硅钢片的数据表或老师给定参数，仓库不填猜测值。对应数据记录至少应注明材料牌号、频率适用范围和来源。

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

