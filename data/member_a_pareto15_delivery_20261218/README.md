# 成员A：15组Pareto方案电磁回代交付与汇总核对（2026-12-18）

15组P_REP01至P_REP15的电磁汇总文件已收到，完成编号、功率、字段映射与清单记录哈希的交叉核对。A已确认将本机生成的热源交接ZIP发给B。本目录保存原样提供的5个轻量文件及独立核对结果；大ZIP与原始场值不在本目录。

## 核对结果

| 项目 | 结果 |
|---|---|
| 编号 | 两份功率表各15个唯一编号，与C代表方案集合一致 |
| 完成记录 | EM_SOURCE_EXPORT_COMPLETE；累计成功求解记录15，导出15，失败清单为空 |
| 两份功率表 | 6项功率逐ID相同，最大绝对差0 W |
| 功率恒等式 | 最大绝对残差1.4210854715202004e-14 W |
| 交接表文件哈希 | 与handoff_status.json中的summary_sha256一致 |
| 源文件哈希记录 | 15项JSON及15项NPZ在两份清单中的记录逐一一致 |
| 全绕组总损耗 | 63.181987210561至76.85268025405958 W |
| 未加载端部铜损 | 0.009900644914888351至0.030939197144752933 W |
| 与C总损耗预测对照 | MAPE=0.8774860311495457%，最大RE=2.047910689460227%，最大绝对差1.5738742540595752 W |

相对误差分母为电磁回算的`P_total_model_W`，MAPE为15个代表点绝对相对误差的算术平均。本次只核对电磁损耗；这15个优化点不属于随机测试集，误差不能替代C的独立测试集指标，也不构成实验精度。

`new_solves_this_invocation=0`指最后一次收集/打包没有新增求解；同一报告同时记录`total_successful_solver_output_runs=15`、`verified_existing_cases_skipped=15`，两者不矛盾。

## 文件

- `em_loss_accounting.csv`：A原损耗账本。
- `power_handoff.csv`：规范字段、源文件相对路径和记录哈希。
- `collection_report.json`、`handoff_status.json`、`package_record.json`：原样保留的运行/打包报告。
- `summary_audit.json`：本次独立核对结果及接收文件的字节SHA-256。
- `em_prediction_comparison.csv`：按sample_id连接C预测与A回算的15行电磁损耗误差。

C预测来源：[正式交付预测表](../member_c_v1_delivery_20261218/pareto_representative_predictions.csv)，接收版本SHA-256为`10b153db91ef0e8e9057049971de073389eba052e8cfa6fbd2c2dcae1470a85e`。

## 热源包与核对边界

包名`pareto15_EM_handoff.zip`，记录大小167038142字节，记录SHA-256：

`2e7a0e2c9b5cea117267309e317a5c11ee05d73f1bcf510883d0193921918e74`

本次实际收到5个轻量文件，未收到ZIP、原始FEMM场、源JSON或NPZ。因此已验证的是表间数值与清单间哈希记录的一致性；没有对ZIP和30个源文件的实际字节重新计算哈希，也没有独立重建原场。不能将其标作原场独立验收或实验验证。

所有15组温升字段仍空、thermal_solved=False、physical_validation_passed=False。B接续冻结无epsilon的2 mm单向热场，保留能量/残差与网格检查；C随后汇总温升及完整回代误差。总损耗目标使用`P_total_model_W`，热场平衡使用`P_loaded_2d_W`，端部铜损单列。本批仅用于优化回代，不自动并入已冻结的训练/验证/测试集。
