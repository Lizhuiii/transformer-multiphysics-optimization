# 成员 B：Pareto15 冻结 V1 热场交付（2026-12-14）

本目录是 15 组 Pareto 方案（`P_REP01`–`P_REP15`）在**冻结单向二维固定损耗 V1 协议**下的热场实算轻量交付表，供 C 同学汇总预测值与实算值误差。

- 求解器：`code/run_pilot6_thermal.py`（脚本 SHA-256 记录在 `output_checksums_sha256.txt` 首行）。
- 热源版本：`COURSE_EM_LOSS50_ASSUMED_V1`，来源 `DECLARED_COURSE_MODEL_ESTIMATE`。
- 网格：8 / 4 / 2 mm 三套，细网格最大步长 2 mm；4/2 mm 最高温升差判据 ≤ 1%。
- **未开启 Picard 迭代**，无温度反馈；固定热导率与对流系数，`h_conv` 取自各样本 copper JSON 的 `design.h_conv`（15 组均为 10.0 W/(m²·K)）。
- 环境温度 20 °C。

## 两个功率字段的口径（不要混用）

| 字段 | 含义 | 组成 |
|---|---|---|
| `P_total_model_W` | A 侧电磁模型给出的**总损耗** | 铁损 + 全部铜损（含二维域外的端部铜损） |
| `P_loaded_2d_W` | **二维热场实际加载**的功率 | 铁损 + 二维域内有效铜损；端部铜损另行记录、不进入二维求解 |

本轮 15 组的端部未映射铜损约 0.010–0.031 W，因此 `P_total_model_W` 略大于 `P_loaded_2d_W`。热场温度对应的是 `P_loaded_2d_W`，做误差汇总时请勿用 `P_total_model_W` 反推温度。

## 文件

| 文件 | 行数 | 内容 |
|---|---:|---|
| `v1_pareto15_summary.csv` | 15 | 供 C 汇总的主表：两个功率字段、最高温升、条件最高温度、绕组/铁心平均温度、h、能量与线性残差、网格判据、验收状态 |
| `v1_pareto15_run_manifest.csv` | 15 | 逐样本运行清单：输入 JSON、`run_manifest.json`、`summary.csv` 与校验文件引用、模型版本及未标定标记 |
| `output_checksums_sha256.txt` | 15 组全部输出 | 与 `results/thermal_pareto15_v1/` 完全一致的 SHA-256 清单（含求解器脚本哈希） |

## 验收结果

- 验收：**15/15 PASS**。
- 最高温升范围：**33.74–38.39 K**；条件最高温度 53.74–58.39 °C。
- 能量相对不平衡最大 **4.74e-12**；线性相对残差最大 **2.98e-11**。
- 4/2 mm 最高温升相对差最大 **0.0387%**，全部满足 ≤ 1%。

## 字段口径

- `max_rise_K = conditional_T_max_C − 20`。
- `T_winding_mean_C`：二维绕组区域面积加权平均温度（模型轴向深度一致，等效体积加权）。
- `T_core_mean_C`：铁心区域平均温度。
- `medium_fine_max_rise_delta_pct`：4 mm 与 2 mm 细网格最高温升的相对差（%）。
- `mesh_1pct_criterion_passed`：上项是否 ≤ 1%。
- `acceptance_status`：网格、能量、线性残差三项同时满足才为 PASS。

## 追溯与固定版本入口

| 项目 | 值 |
|---|---|
| 求解器仓库路径 | `code/run_pilot6_thermal.py` |
| 固定版本 commit | `184c386671e3c5df4ba89b6b07ea4a8f04f17779`（2026-12-10，提交说明：Add member-a remaining-114 handoff data pipeline, protect large files, batch-114 thermal results） |
| Windows 检出文件 SHA-256 | `f2d8c526f1c5ff77fa07bd6f0ff3468f1d0d427d034df77d39b59155e2dd30c1` |
| 仓库规范化 blob（LF）SHA-256 | `1a5877455b3f4112070b2297326d62a59813ae7c04490da05dae5d1378d75ce2` |

核对结果：

- 本地 `code/run_pilot6_thermal.py` 的实际 SHA-256 与 `output_checksums_sha256.txt` 中 `run_pilot6_thermal.py` 条目、以及 `v1_pareto15_run_manifest.csv` 全部 15 行 `solver_sha256` **100% 一致**，均为 `f2d8c526…30c1`。
- 该 commit 是仓库中最后一次修改此文件的提交；其 Git blob 为 LF 存储。仓库 `.gitattributes` 使用 `* text=auto` 且本机 `core.autocrlf=true`，检出到 Windows 时转为 CRLF，因此检出文件字节哈希为 `f2d8c526…`，而 blob 哈希为 `1a587745…`。两者在换行归一化后逐字节相同，物理与数值逻辑无差异。
- 复核命令（在仓库根目录执行）：

```powershell
Get-FileHash code\run_pilot6_thermal.py -Algorithm SHA256
git cat-file blob 184c386:code/run_pilot6_thermal.py | Out-File -Encoding ascii $env:TEMP\solver_lf.py
Get-FileHash $env:TEMP\solver_lf.py -Algorithm SHA256
```

- 源码不重复打包进原始结果 ZIP：固定版本的求解器已随仓库 commit `184c386` 提供，ZIP 内只保留结果场文件与 `output_checksums_sha256.txt`，避免同一版本出现两份副本而产生版本歧义。核验时先用上述命令取得 `f2d8c526…` 的检出文件，再对照 ZIP 内的校验清单。

## 版本与协议对应关系

本交付同时涉及三类标识，含义不同，不能互相替代：

| 层级 | 标识 | 含义 |
|---|---|---|
| 电磁损耗版本字段 `course_model_version` | `COURSE_EM_LOSS50_ASSUMED_V1` | A 侧电磁模型输出的损耗口径版本（课程 50% 损耗假设）。它只说明“热源从哪一版电磁结果来”，不描述热场求解协议。 |
| 课程 V1 主线 | 单向二维固定损耗 V1 | 组长确认的论文主线口径：单向热场、固定损耗、不开启 Picard 温度反馈。 |
| 冻结二维稳态数值协议 | `run_pilot6_thermal.py` 的 `model_revision` | 8/4/2 mm 三套网格；以 4 mm 与 2 mm 最高温升相对差 ≤ 1% 作为网格收敛判据；逐样本检查能量相对不平衡与线性残差；细网格最大步长 2 mm；单向固定热源；未开启温度反馈。 |

对应关系说明：

1. `course_model_version` 是输入侧字段，出现在 `v1_pareto15_summary.csv` 对应的运行清单与原始 `summary.csv` 中；同一字段也出现在 `data/member_b_v1_delivery_20261210/` 的 114 组交付中，说明两批结果使用同一版电磁损耗口径。
2. 课程 V1 是论文主线口径，本目录 15 组结果与 114 组结果均属于该口径，未混入任何温度反馈迭代。
3. 冻结数值协议由 `run_pilot6_thermal.py` 实现，本目录的 `energy_relative_error`、`linear_relative_residual`、`medium_fine_max_rise_delta_pct`、`mesh_1pct_criterion_passed`、`acceptance_status` 均为该协议的直接输出。
4. 三项未标定标记（`usable_for_physical_temperature_prediction`、`physical_validation_passed`、`complete_training_label_available`）在两批交付中均为 `false`，与协议版本无关，表示尚未完成物理验证与正式标签放行。

## 使用限制

- 全部样本保留 `usable_for_physical_temperature_prediction = false`、`physical_validation_passed = false`、`complete_training_label_available = false`。
- 本目录为课程模型假设下的数值结果，可用于接口核对与误差汇总，不构成物理验证或正式训练标签放行。
- 原始逐样本输出（NPZ/PNG/JSON）位于 `results/thermal_pareto15_v1/`，保留在本地并按 `.gitignore` 忽略；本目录只含 CSV/TXT/Markdown 轻量文件。
