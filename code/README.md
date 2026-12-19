> **A的LHS试跑入口（2026-12-07）：** `run_member_a_course_batch.py --prepare-only`准备任务，`--run`在Windows FEMM实际运行，`--collect-only --run-dir ...`核验已有记录。根目录`run_member_a_course_pilot.bat`是一键入口。14项新批处理测试及20项相关回归测试通过；尚未产生新电磁场。见[操作说明](../docs/成员A_六组电磁试跑准备与运行_20261207.md)。

# 代码目录

> **2026-12-07 单向模型数据准备：** `prepare_course_model_oneway.py`重建5组课程基准与候选预检；`check_course_model_oneway.py`核对版本、目标、标记、原场和边界散热；`test_course_model_oneway.py`检查8种关键准入行为。见[运行说明](../data/course_model_oneway_v1/README.md)。只整理核验，无新增场求解。C须另行适配新版字段和fine元数据，不能把旧valid改true绕过准入。

> **2026-11-26 成员A电磁/损耗交付代码：** `complete_member_a_em.py`复核31个原场并导出逐单元铁损；`check_member_a_em_release.py`检查5组空间源和功率；`test_member_a_em_completion.py`含6项数值测试；`build_member_a_em_dataset.py`合并设计与损耗；`plot_member_a_em_release.py`生成第三章两图。[运行与依赖](../data/member_a_em_release_20261126/README.md)。现成数据检查不需要FEMM；重新导出需要原归档。以下为较早记录。

> **2026-11-26 新增核查工具：** `check_dc16_handoff.py`只需标准库核对DC16交接；`review_member_b_active_release.py`用当前原输入复核B旧包；`run_ei230va_followup.py`与`analyze_ei230va_followup.py`计算/汇总预定DC与AC假设工况，另有针对性测试。见[总入口](../docs/成员A_进度核查交接与参考计算总入口_20261126.md)。原v1求解器与正式磁场/热源保持原状。

> **DC16三维试算：** `solve_ei230va_dc16_3d.py`求解冻结v1假设几何，`analyze_ei230va_dc16_3d.py`从原始场值复算图表，`test_ei230va_dc16_3d.py`核对解析导热和功率/边界。三维依赖单列于`requirements_reference_dc16.txt`。见[运行方法](../docs/成员A_DC16三维几何测点核对与试算_20261120.md)；已完成结果归档于`data/reference_cases/ei230va_dc16_3d_assumed_v1/raw_runs/`。尚非实验验证通过。

> **2026-11-20 新增工具：** `digitize_zhang2011_candidate.py`提取原曲线，`audit_zhang2011_digitization.py`复核像素敏感性，`extract_protolam_reference.py`只提取60 Hz对照表，`audit_core_conversion_coverage.py`复核实际磁场范围，`build_core_loss_extension_candidate.py`生成明确标记的两端估计。
> 实测参考核验入口为`python code/check_ei230va_reference.py`（仅Python标准库），Windows可双击`run_member_a_reference_check.bat`；它不求解热场。文献读表复算另需`xlrd`、`openpyxl`且不运行宏；导入原始数据的脚本需要文献文件或实际求解原始包。详见[完整同步清单](../docs/成员A_本轮完整同步清单_20261120.md)。

> 2026-11-19 成员A最新版：15组空气域实算及局部网格诊断已完成，联合1%判据未通过；最新数据、论文补充和成员B热源入口见[最新版同步索引](../docs/成员A_最新版同步索引_20261119.md)。

> 2026-11-17 新结果：v2八档励磁扫描及25、50、100 RMS A·turn三组网格验证已完成；三组磁密偏差满足当前3%判据。S001～S005设计批量表仍为旧版本，额定点及铁损未定。以[本轮实算核验](../docs/成员A_v2实算结果核验.md)和新版第3章为当前状态，下文旧数值仅供追溯。


本目录保存电磁场、热场、耦合、代理模型和多目标优化代码。当前可运行的电磁场链路已由成员 A 完成，热场、代理模型和优化模块由 B、C 继续补充。

## 运行环境

- Windows 10/11，FEMM 4.2 已安装（本机路径为 `C:\femm42\bin\femm.exe`）。
- Python 3.10 及以上，安装 `pywin32`、`numpy`、`matplotlib`。
- 在仓库根目录运行脚本，路径和输出目录都按仓库根目录解释。

先确认依赖可用：

```bash
python -c "import win32com.client, numpy, matplotlib; print('ok')"
```

FEMM 4.2 通过 COM 接口调用，Windows 上不要在命令行拼 `femm.exe lua-script=...`。脚本内部使用：

```python
import win32com.client
app = win32com.client.Dispatch("femm.ActiveFEMM")
app.mlab2femm("dofile('绝对路径/model.lua')")
```

## 当前文件

| 文件 | 职责 | 负责人 |
|---|---|---|
| `em_model.py` | 5 个设计变量、派生几何、绕组窗口检查、电流密度和铜损估算 | A（江玉婷） |
| `build_femm_model.py` | 生成 FEMM Lua 模型；可加 `--run` 通过 COM 求解并导出结果 | A（江玉婷） |
| `run_batch.py` | 读取 `data/design_samples.csv`，批量运行并合并 `data/fem_results.csv` | A（江玉婷） |
| `mesh_convergence.py` | 对 S001 跑粗、中、细三套网格，输出偏差统计 | A（江玉婷） |
| `plot_geometry.py` | 绘制铁心、窗口和主副绕组二维剖面 | A（江玉婷） |
| `plot_femm_fields.py` | 从 `--figures` 导出的场数据生成网格、磁密、磁力线和损耗密度图 | A（江玉婷） |
| `plot_mesh_convergence.py` | 绘制网格无关性偏差图 | A（江玉婷） |
| `test_em_model.py` | 设计变量、几何、结果字段和脚本生成的自检 | A（江玉婷） |
| `check_design_space.py` | 检查设计空间四个角的可行性 | A（江玉婷） |
| `thermal_demo.py` | 热场边界条件演示，供 B 扩展 | B |
| `prepare_samples.py` | 拉丁超立方采样、标签核查与固定数据集划分 | C |
| `audit_member_c_handoff.py` | 核查归档的 S001～S005 电磁结果、有效段铜损热源和条件温升 | C |
| `member_c_physics.py` | 12 维几何/电磁/对流物理特征、数据来源门控与明确标记的合成管线测试器 | C |
| `surrogate.py` | 纯数据 MLP 与物理约束 MLP（铜损/对流下界 + 解析单调性正则）训练与评估 | C |
| `optimize.py` | 约束 NSGA-II 多目标优化、10–20 个代表 Pareto 点抽取及回代误差/效率核验 | C |
| `plot_member_c.py` | 生成第 6、7 章 LHS 分布、代理模型误差对比、Pareto 前沿与回代误差图 | C |
| `run_all.py` | 仓库离线核查（`--mode check`）、合成管线演练（`--mode synthetic-demo`）与真实运行入口（`--mode real`） | C |
| `test_member_c.py` | 成员 C 采样划分、防泄漏、物理约束训练、NSGA-II 与回代验证单元测试 | C |

### 成员 C 一键运行与复现入口

```bash
# 1. 离线核对（校验 120 组 LHS 可行性、A 11-26 电磁交付、B 12-05 条件热汇总及 C 单元测试）
python code/run_all.py --mode check

# 2. 合成管线全流程演练（输出明确标记 SYNTHETIC_PIPELINE_TEST_NOT_FEM，保存至 results/member_c_synthetic_demo/）
python code/run_all.py --mode synthetic-demo

# 3. 正式数据运行（待 A+B 交付 120 组完整耦合标签 CSV 后执行）
python code/run_all.py --mode real --samples data/design_samples_lhs.csv --results <FEM_THERMAL_RESULTS_CSV> --ambient-c 20
```

## C 的采样与训练数据准备

`data/design_samples_lhs.csv` 包含 120 组按 `data/design_space.csv` 生成的候选设计，随机种子为 42。脚本对 5 个变量分别分层采样，匝数映射到整数；派生尺寸 `core_h` 和几何检查复用电磁模型。重新生成到新路径可核对采样结果。

```bash
python code/prepare_samples.py sample --count 120 --seed 42 --output results/lhs_check.csv
```

主数据集按 **50 Hz、50 RMS A·turn、中网格**计算。25 和 100 RMS A·turn 的结果用于励磁敏感性分析，单独归档。比较口径为规定励磁下的数值结果，容量约束不进入本数据准备流程。

铁损参数定稿后，A 批算时将 `run_batch.py` 的 `--samples` 指向 `data/design_samples_lhs.csv`，指定 `--mmf 50 --mesh medium` 及已标定的铁损系数，并使用独立的结果文件与求解目录。B 在同一批次结果中按 `sample_id` 补齐温度。CSV 没有励磁和网格字段，输入批次的工况应从 A、B 的求解配置核对。

待同批次标签齐全后，按实际环境温度运行。下面以 20 °C 为例。

```bash
python code/prepare_samples.py prepare --samples data/design_samples_lhs.csv --results results/fem_results_lhs_50at.csv --ambient-c 20 --seed 42 --outdir results/member_c_baseline
```

- `dataset.csv` 保留 `valid=1` 且有有限总损耗和最高温度的行，标签为总损耗（W）和最高温升（K，最高温度减环境温度）。
- `sample_quality.csv` 为每个设计记录可用状态及排除原因，原始 CSV 保留。
- `split_indices.csv` 按 `sample_id` 固定训练、验证、测试归属，比例约 70/15/15。120 组全部有效时为 84/18/18。少于 3 组时只输出核查结果和数据表。正式训练和模型对比使用同一份索引。
- `metadata.json` 记录目标工况、环境温度、随机种子及各组样本数。命令要求使用新输出目录，以保留已生成的数据和划分。

### S001～S005 交接检查

```bash
python code/audit_member_c_handoff.py --output results/member_c_handoff_audit.csv
```

脚本读取 A 的基准结果表和热源 JSON，以及 B 归档 ZIP 内的汇总表和运行清单。报告按样本编号列出有效段铜损功率、B 的加载功率、条件温升、源文件哈希匹配状态和正式标签缺失原因。`source_hash_mismatch` 表示归档清单记录的哈希与当前仓库源文件不一致，即使加载功率一致也应保留这项差异。条件温升仅用于交接核查，正式标签资格仍由 FEM 结果表按原有规则判断。

## 单工况电磁计算

生成模型并直接求解：

```bash
python code/build_femm_model.py --sample-id S001 --mesh medium --figures --run
```

输出在 `results/femm/S001/`：

- `model.lua`：完整 FEMM 建模脚本。
- `model.fem`、`model.ans`：FEMM 工程和求解结果。
- `design.json`：设计变量、几何坐标、材料、网格和损耗参数。
- `fem_results.csv`：一行标准结果，可并入 `data/fem_results.csv`。
- `diagnostics.csv`：铁心体积、`B_max`、`B_rms`、`J_max`、各绕组电流/磁链和损耗状态。
- `export/`：`--figures` 生成的场采样和网格 CSV，供 Python 绘图。

只生成脚本、不启动 FEMM 时去掉 `--run`。修改激励安匝数用 `--mmf`；默认 `1500 A-turns`（RMS）。

## 批量样本

```bash
python code/run_batch.py --mesh medium --keep-going
```

脚本按 `sample_id` 更新总表，保留 B 已填写的 `T_max`、`T_avg`。常用参数：

```bash
python code/run_batch.py --mesh coarse --limit 2
python code/run_batch.py --mesh medium --figures --keep-going
```

`--keep-going` 表示单个样本失败后继续跑其余样本；`--skip-existing` 当前已禁用，防止复用不同配置的旧结果。

FEMM 系数确认后追加：

```bash
python code/run_batch.py --mesh medium --keep-going \
  --core-kh KH --core-alpha ALPHA --core-ke KE
```

三个系数必须同时给出，不能只给其中一两个。

## 网格无关性

```bash
python code/mesh_convergence.py --sample-id S001
```

脚本依次跑粗、中、细网格，默认把结果写到 `data/mesh_convergence.csv`。当前 S001 结果：

| 网格 | 单元数 | 节点数 | B_max (T) | B_rms (T) | P_cu (W) |
|---|---:|---:|---:|---:|---:|
| coarse | 14 825 | 7 555 | 2.4971 | 1.6200 | 90.80 |
| medium | 33 475 | 16 881 | 2.4911 | 1.6192 | 90.80 |
| fine | 101 800 | 51 042 | 2.4345 | 1.6184 | 90.80 |

中等网格相对细网格：`B_max` 偏差 2.27%，`B_rms` 偏差 0.05%，`P_cu` 偏差 0，满足 3% 判据。

## 绘图

```bash
python code/plot_geometry.py
python code/plot_femm_fields.py --case results/femm/S001
python code/plot_mesh_convergence.py
```

`plot_femm_fields.py` 需要该工况先带 `--figures` 求解。输出的图写入 `figures/`，论文中由 `make_chapter3.py` 引用。

## 电磁模型约定

- 铁心材料为 FEMM 材料库 `M-19 Steel`，直接使用其非线性 B-H 曲线，不使用线性 `mu_r = 5000`。线性材料会把 `B_max` 推到约 26.7 T，结果不可用。
- 频率 50 Hz，二维平面模型，叠片深度 0.12 m。
- 副边开路（`secondary_current_ratio = 0`），主边施加额定安匝建立铁心磁场。最初让主副边同时通反向电流会使磁通几乎抵消，`B_max` 仅约 0.006 T，不能作为铁心工作点。
- 铜损按额定负载的 `I^2 R` 独立计算，不依赖副边是否开路；因此 `P_cu` 与 FEMM 中的副边电流为零并不矛盾。
- 1500 A-turns 下 `B_max` 约为 2.43～2.54 T，铁心已进入饱和段。该工作点会压缩不同设计之间的磁场差异，后续应补充 600～900 A-turns 的低饱和对照样本。
- `mi_setblockprop` 的 `automesh` 参数必须为 `0`。若写成 `1`，FEMM 会忽略 `meshsize`，粗、中、细三套网格会生成相同模型，网格无关性检查失效。

## 铁损标定

铁损采用 Steinmetz 后处理：

```text
p_hyst = k_h f B^alpha
p_eddy = k_e f^2 B^2
P_core = integral(p_hyst dV)
P_eddy = integral(p_eddy dV)
P_total = P_core + P_eddy + P_cu
```

`k_h`、`alpha`、`k_e` 必须来自 M-19 硅钢片数据表或老师给定参数，并记录来源、单位和适用频率范围。仓库不填猜测值。未标定时 `P_core`、`P_eddy`、`P_total` 写 `nan`，`valid = 0`，但 `B_max`、`B_rms`、`P_cu`、`J_max` 仍可用于分析和代理模型的特征输入。

## 测试

```bash
python code/test_em_model.py
python -B -m py_compile code/build_femm_model.py code/run_batch.py code/mesh_convergence.py code/plot_femm_fields.py
```

测试只检查几何、结果字段和脚本生成逻辑，不会自动启动 FEMM。真正的求解验证以 `diagnostics.csv` 和 `data/fem_results.csv` 为准。

## v2结果汇总与重绘

运行 `python code/summarize_v2_results.py` 可从已提交的摘要CSV重绘两张v2新图，不执行FEMM。默认新版单工况目录为`results/femm_v2/`，批量表为`data/fem_results_v2.csv`，网格表为`data/mesh_convergence_v2.csv`；旧版本同名目录和表不要混用。最终工作点未选定，不能把改变励磁带来的铜损降低解释为同输出节能。


## 成员A 2026年11月18日新增入口

- `run_member_a_designs.py`：50 RMS A·turn下五组实际求解与场导出。
- `run_member_a_mesh_designs.py`：复用冻结中网格，补充四组粗、细网格与比较。
- `analyze_designs_50.py`、`analyze_mesh_designs50.py`：原始结果核验与论文图重绘。
- `audit_copper_geometry.py`：旧匝长公式的独立核对。
- `postprocess_copper_v2.py`：声明矩形绕组模型后的独立铜损后处理与有效段热源。
- `export_thermal_handoff.py`：历史铜损映射测试入口，源功率沿用旧公式；完整热源应以新版本说明为准。

五组基准计算与补充网格求解均已完成，无需重复运行。新铜损结果属于声明假设下的数值模型，不覆盖历史解文件，铁损与温度仍缺失；相关测试共49项通过。组员C的采样入口和说明保留。


## 成员A 后续验证与交接更新

空气域检查与铁心单元复磁密导出入口为 `run_member_a_air_check_50.bat`，15组空气域实算已完成并核验，联合1%判据未通过。铁损接收检查仍为blocked，不填入猜测损耗。完整安排见 `docs/成员A_阶段交接与后续验证安排_20261118.md`；离线整包核对入口为 `code/check_member_a_release.py`。


## 成员A 空气域实算核验更新 2026年11月19日

15次空气域FEMM实算已完成并核验；2倍与4倍边距下五组最大磁密偏差为1.0116%至1.5507%，空间均方根偏差均小于0.05%，联合1%判据未通过。无需重复旧运行。论文与交接的最新补充见 `docs/成员A_空气域实算核验与论文补充_20261119.md`（有同名Word）；原始域网格比较不替代本次空气域验证。铁损、完整热场和优化仍未完成。


2026-11-19局部网格诊断：2倍与4倍域的峰值单元面积均增大，说明局部三角剖分并不一致；当前尚未隔离边界截断与局部离散影响。详见docs/成员A_空气域局部网格诊断_20261119.md。本轮未新增FEMM求解，联合1%判据仍未通过。
