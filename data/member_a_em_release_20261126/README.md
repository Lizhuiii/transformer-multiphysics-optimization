# 成员A：50 Hz电磁与损耗交付（2026-11-26）

负责人江玉婷。版本 `COURSE_EM_LOSS50_ASSUMED_V1`：在明确声明的课程数值假设下交付五组电磁损耗及空间源，不是实测材料标定或完整温度标签。主结果采用五组原始空气域细网格；50 Hz、50 RMS A·turn、主电流50/N、副绕组开路、叠片深度0.12 m。

| 设计 | 估计总铁损 W | 全绕组铜损 W | 模型总损耗 W |
|---|---:|---:|---:|
| S001 | 92.098576 | 0.033069 | 92.131645 |
| S002 | 93.852678 | 0.179578 | 94.032256 |
| S003 | 76.837714 | 0.016394 | 76.854108 |
| S004 | 79.257937 | 0.080984 | 79.338921 |
| S005 | 103.865126 | 0.029800 | 103.894926 |

## 文件和使用顺序

| 文件 | 用途 |
|---|---|
| `course_model_contract.json` | 冻结材料对应、曲线、密度、叠片、励磁及数值筛查口径 |
| `S001_MODEL_ESTIMATE.json` 至 `S005_MODEL_ESTIMATE.json` | 每组几何、铜源、铁心场路径、损耗账本、适用标记 |
| `fields/*_core_MODEL_ESTIMATE.npz` | 五组原三角网格及逐单元磁密、铁心热源，共433,305个铁心三角形 |
| `electromagnetic_design_dataset_MODEL_ESTIMATE.csv` | 五组设计变量、电流、磁密与模型损耗，温度列留空 |
| `electromagnetic_design_dataset_metadata.json` | 设计输入与合并表哈希、单位、字段限制 |
| `five_design_loss_accounting_MODEL_ESTIMATE.csv` | 模型总损耗、二维映射功率及域外端部功率 |
| `case_loss_integrals_MODEL_ESTIMATE.csv` | 31个原始算例的复核与损耗积分 |
| `numerical_loss_screens.csv` | 13项积分数值比较；不替代历史峰值/RMS判据 |
| `loss_assumption_sensitivity.csv` | 三种端点模型、像素上下情景、无填充修正对照，共30行 |
| `numerical_and_source_review.json` | 原始文件哈希、场值重建差异、模型及核查状态 |
| `source_geometry_power_check.json` | 几何、SVD、体积、qV及总功率核对结果 |
| `release_manifest.json` | 本轮文件的SHA-256；不包含清单自身 |

## NPZ字段与单位

用 `numpy.load(path, allow_pickle=False)` 读取。铁心源在原三角单元上分片常数，勿把质心点插值当成功率守恒映射。

| 字段 | 含义 / 单位 |
|---|---|
| `nodes_m`, `triangles` | 二维节点m；三角形索引从0开始，索引到`nodes_m` |
| `original_node_id`, `element_id` | 原FEMM节点/单元编号，从1开始，用于追溯 |
| `centroid_m`, `volume_m3` | 质心m、面积乘0.12 m后的体积m³ |
| `Bx_peak_T`, `By_peak_T` | 复数峰值相量T，绝不能再额外乘√2 |
| `B_major_bulk_T`, `B_minor_bulk_T` | 交流磁密椭圆长、短半轴T |
| `B_steel_proxy_T` | `B_major_bulk_T/0.98`，声明的片内磁密近似T |
| `specific_total_core_loss_W_kg` | 50 Hz总铁损曲线估计W/kg，未拆磁滞/涡流 |
| `q_core_W_m3` | `7650×0.98×specific_total_core_loss_W_kg`，W/m³ |
| `allocated_core_power_W` | `q_core_W_m3×volume_m3`，W |

0.2–1.5 T内插原文数字化曲线，外侧采用端点归一B²+B⁴估计；0为理论零点，越过0–2.1 T直接拒绝，禁止截断钳位。密度7650 kg/m³、近似材料对应和磁密换算属于课程假设。细网格主结果的片内磁密最高约1.771–2.004 T；两端估计所占总铁损约0.61%–1.18%，仍不等于已获得真实端点数据。

模型总损耗＝总铁损估计＋全绕组直流铜损。二维映射功率＝铁心源＋有效直线铜源，另加未映射端部铜损才等于模型总损耗。不要再次叠加FEMM涡流损耗，不要把端部铜损重复分配到二维矩形。

## 数值核查与限制

31个既有FEMM算例已核对来源并从原始复数节点磁位重建磁密。五组中/细网格总铁损差异0.111%–0.235%，两倍/四倍空气域积分差异0.006%–0.068%，满足本轮预先声明的积分1%筛查。历史峰值/RMS联合1%空气域判据仍未通过，S003局部峰值仍未收敛。此处未新增FEMM场求解，完成的是既有场解的损耗后处理。

像素上下情景不是统计置信区间；三种端点模型接近不能当作实际误差小。五组均未生成温度，没有执行热场、耦合或优化，也不表示足够训练完整代理模型。`physical_validation_passed`、`hotspot_convergence_passed`、`complete_thermal_source_available`、`complete_training_label_available`均为false。

## 复核与复现

仓库根目录执行（Python、NumPy、Matplotlib；现成释放数据的检查不需要FEMM）：

```bash
python code/check_member_a_em_release.py
python -m unittest discover -s code -p test_member_a_em_completion.py -v
python code/build_member_a_em_dataset.py
python code/plot_member_a_em_release.py
python paper/build_member_a_chapters.py --chapter 3
```

从原场完整重算还需原始归档包按`numerical_and_source_review.json`中的`source_relative_path`组织，执行`python code/complete_member_a_em.py --raw-root 原始归档根目录`；仓库不重复提交大型原FEMM工程。导出器同时依赖仓库既有曲线、扩展模型和来源清单。图表重画不需要原工程。

[成员A完成说明](../../docs/成员A_电磁与损耗任务完成说明_20261126.md) · [第三章](../../paper/sections/第3章_电磁场模型_江玉婷.md)
