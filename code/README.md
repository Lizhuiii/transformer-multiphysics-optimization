# 代码目录

本目录保存电磁场、热场、耦合、代理模型和多目标优化代码。

## 计划模块

| 文件 | 职责 | 负责人 |
|---|---|---|
| `em_model.py` | 设计变量、派生几何、绕组窗口检查和铜损估算 | A（江玉婷） |
| `build_femm_model.py` | 根据 5 个设计变量生成 FEMM Lua 建模脚本 | A（江玉婷） |
| `plot_geometry.py` | 绘制二维铁心、窗口和主副绕组剖面图 | A（江玉婷） |
| `em_solver.py` | 电磁场计算、涡流与损耗提取（后续批量封装） | A |
| `thermal_solver.py` | 温度场计算与边界条件 | B |
| `coupling.py` | 损耗映射、Picard 耦合与能量守恒检查 | B |
| `surrogate.py` | 数据划分、MLP 与物理约束代理模型 | C |
| `optimize.py` | NSGA-II 多目标优化与 Pareto 分析 | C |
| `plotting.py` | 论文图表统一生成 | 各模块负责人 |

## 开发约定

- 所有随机过程固定 `seed = 42`，并记录软件版本和关键参数。
- 模块之间只通过约定的 CSV 字段和函数输入输出连接，不直接修改对方文件。
- 先保证单工况可运行，再扩展到批量计算和优化。
- 提交前至少完成一次从原始样本到主结果图的复现检查。
- 大型有限元工程文件不进入 Git，只提交求解脚本、参数配置和清理后的结果数据。

## 当前可用脚本

在仓库根目录运行：

```bash
python code/em_model.py --demo
```

该脚本只使用 Python 标准库，不依赖 FEMM，可以先用来检查设计变量和几何是否合理。

生成一版 FEMM 模型：

```bash
python code/build_femm_model.py --sample-id S001
```

输出在 `results/femm/S001/`，包括 `model.lua`、`design.json` 和运行说明。安装 FEMM 4.2 后可以加 `--run` 直接启动：

```bash
python code/build_femm_model.py --sample-id S001 --run
```

FEMM 运行后会生成：

- `fem_results.csv`：可直接并入 `data/fem_results.csv` 的单行结果。
- `diagnostics.csv`：铁心体积、`B_max`、`B_rms`、各绕组电路属性和损耗模型状态。

网格档位用 `--mesh coarse|medium|fine` 选择。三套网格必须保持同一几何和激励：

```bash
python code/build_femm_model.py --sample-id S001 --mesh coarse
python code/build_femm_model.py --sample-id S001 --mesh medium
python code/build_femm_model.py --sample-id S001 --mesh fine
```

铁心损耗必须使用材料数据表中的 Steinmetz 系数，且三项同时提供：

```bash
python code/build_femm_model.py --sample-id S001 --mesh medium \
  --core-kh KH --core-alpha ALPHA --core-ke KE
```

未提供系数时，脚本仍会导出 `B_max`、`J_max` 和诊断量，但 `P_core`、`P_eddy`、`P_total` 写为 `nan`，`valid` 写为 `0`，防止未经标定的损耗进入训练集。

绘制几何图：

```bash
python code/plot_geometry.py
```

运行自检：

```bash
python code/test_em_model.py
```

检查设计空间四角是否都可行：

```bash
python code/check_design_space.py
```

