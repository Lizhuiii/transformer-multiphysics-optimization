# 单向二维课程模型：定义、基准标签与排算

模型：`COURSE_EMTHERMAL_2D_ONEWAY_V1`。约定负责人江玉婷（A），用户已选择单向二维模型。范围、单位、数据准入与负责人以[统一约定](../../docs/课程模型_统一计算与标签约定_江玉婷_20261207.md)和本目录`contract.json`为准。

| 文件 | 含义 |
|---|---|
| `contract.json` | 冻结输入、目标、端部处理、数值门槛、训练/优化条件与分工 |
| `baseline_labels.csv` | 5组已核对的课程基准标签；训练池标记为false |
| `baseline_sources.json` | 既有运行的输入哈希声明、交付温度场哈希及事后源码快照；不伪造运行时记录 |
| `admission_review.json` | A整理后的5组基准/边界散热与120候选预检检查结果 |
| `lhs120_preflight.csv` | 120个候选的几何、单位、50安匝显式输入预检；没有求解标签 |
| `pilot_designs.csv` | 6个优先开发试跑输入；不能进入最终验证/测试 |
| `batch_plan.json` | 试跑顺序、版本、源表语义摘要、各成员待接续事项 |
| `release_manifest.json` | 本次显式发布文件的本地出站SHA-256，清单自身除外 |

两个目标是`P_total_model_W`（W）及`delta_T_cross_section_K`（K）。`P_loaded_2d_W`仅用于热量平衡，含端部的总损耗不等于当前二维域加载功率。环境20℃，h为输入情景，主结构优化固定h=10 W/(m²·K)。

课程准入不等于实验/整机验证。新基准`course_label_eligible=true`；`training_pool_eligible`、`physical_validation_passed`、来源`complete_training_label_available`均保持false。旧正式输入、旧valid=0及B原结果不覆盖。最终训练数据及分组由C另行交付，不能直接套旧valid=1筛选脚本。

在完整仓库根目录执行（需Python与NumPy，已有项目依赖即可）：

```bash
python code/prepare_course_model_oneway.py
python code/check_course_model_oneway.py
python -m unittest discover -s code -p test_course_model_oneway.py -v
```

整理/检查代码读取仓库原5组输入、B交付NPZ和CSV、原候选表；不调用FEMM或热求解器。`em_model.py`只用于输入几何预检，显式覆盖50安匝，不使用其历史铜损估算属性。准备脚本重建派生表，不改contract.json或原结果；来源变更须先版本化。

目前：课程基准5、正式训练池0、正式盲测0、待算LHS候选120、开发试跑6、新增场求解0。
