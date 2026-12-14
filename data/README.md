> **2026-12-14 成员A字段核对与当前入口：** B的114组单向固定损耗V1热场已交付，最高温升与验收表见[member_b_v1_delivery_20261210](member_b_v1_delivery_20261210/README.md)。A按同ID账本逐组核对后，新增[power_mapping_114.csv及核验说明](member_a_power_mapping_20261214/README.md)。优化损耗使用含端部的`P_total_model_W`，热平衡使用`P_loaded_2d_W`，温升使用`delta_T_cross_section_K`。B原表`P_total`只是二维加载功率别名。114组映射通过不等于正式训练准入；C仍需核对版本和追溯、发布课程数据集及固定划分。开发6组不得进入最终验证或测试。下方旧状态供历史追溯。

> **2026-12-08 A六组电磁已验收：** [独立核验记录](member_a_lhs_pilot_20261207/completed_run_review_20261208.json)及[损耗账本](member_a_lhs_pilot_20261207/completed_loss_accounting_20261208.csv)。12个场/6组源通过，热场尚未完成。完整原始ZIP尚未全量入库；下方12月7日准备状态供追溯。

> **成员A六组试跑准备（2026-12-07）：** [输入、解析铜损、任务哈希与环境记录](member_a_lhs_pilot_20261207/README.md)。本目录的新6组铁损和温升仍为空，不是训练标签。

# 数据目录

> **2026-12-07 当前课程标签入口：** [course_model_oneway_v1](course_model_oneway_v1/README.md)保存冻结条件、5组基准标签、120候选预检及6组开发试跑。目标为模型总损耗/二维截面温升；课程准入与训练池、物理验证分开。旧输入和valid=0不覆盖，新CSV不得直接套用下面历史字段筛选。

> **2026-11-26 成员A当前损耗数据：** [member_a_em_release_20261126](member_a_em_release_20261126/README.md)提供五组设计—电磁—估计损耗、JSON接口及原三角网格NPZ。新字段`P_core_MODEL_ESTIMATE_W`为总铁损，不能套用下文旧CSV的“磁滞项＋涡流项”定义。旧正式铜源和`valid=0`未覆盖，无温度训练标签。以下为历史数据说明。

> **2026-11-26 新增归档：** [member_a_handoff_review_20261126](member_a_handoff_review_20261126/)保存远端/B结果核查、机器交接及五组当前输入新场值；[EI参考后续计算](reference_cases/ei230va_followup_assumed_v2/)保存8个预定DC/AC假设工况及原始场值。物理验证未通过，正式原设计标签仍0/5。

> **DC16三维计算归档：** [ei230va_dc16_3d_assumed_v1](reference_cases/ei230va_dc16_3d_assumed_v1/)包含冻结几何、两张结果图、CSV/JSON核验及五次完成运行的原始NPZ场值。候选点不是已定位传感器；`NOT_VALIDATED`结果不能加入正式训练。原文实验与作者仿真仍在相邻参考目录分别保存。

> **2026-11-20 数据状态：** `literature_candidates/`分别保存50 Hz读图候选、60 Hz材料对照、读图敏感性和`MODEL_ESTIMATE`两端估计；这些不覆盖正式热源。`core_heat_scheme_selection_MODEL_ESTIMATE_20261120.json`记录B²+B⁴联调选型。`reference_cases/ei230va_darzhanova2023/`保存独立230 VA参考案例的文献实验温升、作者计算和空白待算模板，不能混入S001–S005训练数据。旧分项损耗字段继续用于追溯，新的总铁损曲线不能解释为已分离的磁滞/涡流损耗。详见[完整同步清单](../docs/成员A_本轮完整同步清单_20261120.md)。

> 2026-11-19 成员A最新版：15组空气域实算及局部网格诊断已完成，联合1%判据未通过；最新数据、论文补充和成员B热源入口见[最新版同步索引](../docs/成员A_最新版同步索引_20261119.md)。

> 2026-11-17 新结果：v2八档励磁扫描及25、50、100 RMS A·turn三组网格验证已完成；三组磁密偏差满足当前3%判据。S001～S005设计批量表仍为旧版本，额定点及铁损未定。以[本轮实算核验](../docs/成员A_v2实算结果核验.md)和新版第3章为当前状态，下文旧数值仅供追溯。


本目录保存设计变量、有限元结果和 Pareto 解数据。所有数值按仓库约定使用 SI 单位，论文展示时可以换算为 mm、kW 和 °C。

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
- `P_cu`：绕组铜损，W；当前按额定负载的均匀化绕组 `I^2 R` 估算。
- `P_total = P_core + P_eddy + P_cu`，W。
- `B_max`：铁心单元质心磁密幅值最大值，T。
- `J_max`：导线内最大电流密度，A/m²。
- `T_max`、`T_avg`：A 留空，由 B 的热场计算补齐，°C。
- `valid = 1` 仅表示电磁结果完整且铁损系数已标定；未标定时保留场量，但损耗列写 `nan`、`valid = 0`。

`mesh_convergence.csv`：

```text
sample_id, mesh, core_volume_m3, B_max_T, B_rms_T, P_cu_W, P_hyst_W, P_eddy_W, P_total_W, valid
```

记录 S001 在粗、中、细三套网格下的铁心体积、磁密和损耗。当前铁损未标定，`P_hyst_W`、`P_eddy_W`、`P_total_W` 为 `nan`，`valid = 0`。网格无关性以 `B_max`、`B_rms` 和 `P_cu` 判断；铁损系数确认后再补损耗列。

`pareto_points.csv`：

```text
sample_id, x_1, x_2, x_3, x_4, x_5, P_total, delta_T_max, source
```

## 当前样本状态

首批 S001～S005 已完成真实 FEMM 求解，结果已写入 `fem_results.csv`：

| 样本 | B_max (T) | B_rms (T) | P_cu (W) | J_max (A/mm²) | valid |
|---|---:|---:|---:|---:|---:|
| S001 | 2.4911 | 1.6192 | 90.80 | 1.59 | 0 |
| S002 | 2.5380 | 1.6506 | 437.56 | 9.55 | 0 |
| S003 | 2.4285 | 1.5745 | 52.04 | 0.66 | 0 |
| S004 | 2.4655 | 1.6096 | 246.49 | 3.90 | 0 |
| S005 | 2.5155 | 1.6080 | 78.62 | 1.31 | 0 |

铁损列仍为 `nan`，原因是 M-19 的 `k_h`、`alpha`、`k_e` 尚未确认。`valid = 0` 不是求解失败；磁场、铜损和电流密度均已得到，只是总损耗尚未闭合。系数确认后重跑并补齐 `P_core`、`P_eddy`、`P_total`，再把 `valid` 置为 1。

## 铁损计算口径

铁心损耗采用 Steinmetz 后处理：

```text
p_core = k_h f B^alpha
p_eddy = k_e f^2 B^2
P_core = integral(p_core dV)
P_eddy = integral(p_eddy dV)
```

`k_h`、`alpha`、`k_e` 必须来自所用硅钢片的数据表或老师给定参数，仓库不填猜测值。对应数据记录至少应注明材料牌号、频率适用范围和来源。

## 单位与质量要求

- 数据文件统一使用 SI 单位，正文展示时可以换算为 mm、kW 和 °C。
- 缺失或计算失败的样本用 `valid = 0` 标记，不直接删除。
- 训练、验证、测试集的划分索引必须单独保存，避免重复调参造成数据泄漏。
- 所有字段名、单位和样本编号以本文件为准，变更前先在组内确认。
- `data/raw/` 用于大型原始导出文件，不提交到 Git；清理后的 CSV 可以提交。
- 含 `nan` 的行不能作为 C 的代理模型训练标签。C 只能使用 `B_max`、`B_rms`、`P_cu`、`J_max` 等已验证字段，或等铁损标定完成后再训练总损耗模型。

## v2实算摘要

`mmf_sweep_v2_checked.csv`含8条粗网格励磁记录；`mesh_v2_checked.csv`含3个励磁值各3档网格的9条记录，偏差以细网格为分母。`v2_result_sources.json`记录四份原始ZIP的校验值。它们是励磁与网格验证数据，不替代待重算的五组设计训练样本，也不包含已标定的铁损或温度标签。


## 成员A 2026年11月18日数据更新

- `designs_50_checked.csv`、`fem_results_v2_benchmark50.csv`：五组基准磁场结果，旧匝长铜损保留为历史值。
- `mesh_designs50_checked.csv`、`mesh_designs50_comparison_checked.csv`：四组补充网格的12行结果与4行偏差。
- `mesh_designs50_baseline/`：冻结的中网格来源与建模文件哈希。
- `winding_model_rect_v1.json`、`copper_v2_50.csv`、`copper_v2_sources.json`：明确假设后的分层电阻与版本化铜损结果。
- `thermal_active_copper_v2_50/`：五组开路副绕组有效段热源；端部铜损未映射，铁心热源为null，不能直接用于完整温升预测。

新增CSV含版本与额外字段，不直接覆盖旧`fem_results.csv`。`P_total`缺失、温度为空、`valid=0`的行仍不能作为完整损耗与温升标签。组员C的`design_samples_lhs.csv`保持不变。


## 成员A 后续验证与交接更新

空气域检查与铁心单元复磁密导出入口为 `run_member_a_air_check_50.bat`，15组空气域实算已完成并核验，联合1%判据未通过。铁损接收检查仍为blocked，不填入猜测损耗。完整安排见 `docs/成员A_阶段交接与后续验证安排_20261118.md`；离线整包核对入口为 `code/check_member_a_release.py`。


## 成员A 空气域实算核验更新 2026年11月19日

15次空气域FEMM实算已完成并核验；2倍与4倍边距下五组最大磁密偏差为1.0116%至1.5507%，空间均方根偏差均小于0.05%，联合1%判据未通过。无需重复旧运行。论文与交接的最新补充见 `docs/成员A_空气域实算核验与论文补充_20261119.md`（有同名Word）；原始域网格比较不替代本次空气域验证。铁损、完整热场和优化仍未完成。


2026-11-19局部网格诊断：2倍与4倍域的峰值单元面积均增大，说明局部三角剖分并不一致；当前尚未隔离边界截断与局部离散影响。详见docs/成员A_空气域局部网格诊断_20261119.md。本轮未新增FEMM求解，联合1%判据仍未通过。
