# 图表目录

> **2026-11-26 第3章当前两图：** `fig_03_14_core_heat_MODEL_ESTIMATE.png`为新稿图3-1（五组铁心源）；`fig_03_15_loss_numerics_MODEL_ESTIMATE.png`为新稿图3-2（损耗、数值检查和敏感性）。均由`code/plot_member_a_em_release.py`读取新交付数据生成，名称后缀保留归档序号；下方旧图号属于旧稿，合并论文时以新正文为准。模型估计不表示实验验证。

本目录保存论文图表和生成脚本。所有图都能由仓库脚本重新生成，数据来源在下方列明。

## 命名规则

```text
fig_章节_序号_内容.png
```

章节和序号与论文中的图号一致，例如 `fig_03_06_mesh_convergence.png` 是第 3 章图 3-6。

## 当前图

| 文件 | 论文图号 | 内容 | 生成脚本 |
|---|---|---|---|
| `fig_03_01_geometry.png` | 图 3-1 | 二维铁心、窗口和主副绕组剖面 | `code/plot_geometry.py` |
| `fig_03_02_mesh.png` | 图 3-2 | S001 中等网格剖分 | `code/plot_femm_fields.py` |
| `fig_03_03_bfield.png` | 图 3-3 | 铁心与窗口磁密分布 | `code/plot_femm_fields.py` |
| `fig_03_04_fluxlines.png` | 图 3-4 | 磁力线分布 | `code/plot_femm_fields.py` |
| `fig_03_05_eddy_density.png` | 图 3-5 | 归一化涡流损耗密度（`B^2` 代理） | `code/plot_femm_fields.py` |
| `fig_03_06_mesh_convergence.png` | 图 3-6 | 中等网格相对细网格的偏差 | `code/plot_mesh_convergence.py` |

## 生成命令

```bash
python code/plot_geometry.py
python code/build_femm_model.py --sample-id S001 --mesh medium --figures --run
python code/plot_femm_fields.py --case results/femm/S001
python code/mesh_convergence.py --sample-id S001
python code/plot_mesh_convergence.py
```

`plot_femm_fields.py` 依赖 `results/femm/S001/export/` 中的 `fields.csv`、`mesh_nodes.csv` 和 `mesh_elements.csv`，因此必须先带 `--figures` 跑一次 S001。

## 归档要求

- 每张图都要能由脚本重新生成，图中使用的数据必须来自 `data/` 或 `results/femm/`。
- 同一张图只保留一个当前版本；旧版本放入 `figures/archive/`，不覆盖历史结果。
- 图中坐标轴、单位、图例和颜色在全文保持一致。
- 论文中使用的最终图由 B 在合并阶段统一检查尺寸、字体和分辨率。
- 论文正文只引用当前文件，不引用预览图或临时渲染图。

## v2实际求解结果图

- `fig_03_08_mmf_sweep_v2.png`：八档修正励磁扫描，对应新版第3章图3-1。
- `fig_03_09_mesh_v2.png`：25、50、100 RMS A·turn中网格相对细网格的偏差，对应新版第3章图3-2。
- 重绘命令：`python code/summarize_v2_results.py`。读取已提交的两份`*_v2_checked.csv`汇总；来源校验值见`data/v2_result_sources.json`。旧图编号仅用于历史稿，不再与新版章内图号一一对应。

## 五组50 RMS A·turn基准结果

新增fig_03_10_designs50_bfield.png、fig_03_11_designs50_fluxlines.png和fig_03_12_designs50_comparison.png，对应新版第三章图3-3至图3-5。用code/analyze_designs_50.py读取实际结果目录重绘；图像采样峰值与单元质心诊断峰值分开记录。

- `fig_03_13_designs50_mesh.png`：第三章图3-6，S002至S005中网格相对细网格的磁密统计量偏差，细网格为分母。
