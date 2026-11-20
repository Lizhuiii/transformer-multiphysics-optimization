# DC16：三维假设几何试算

状态：已计算三档网格和一个同网格气隙导热敏感性，尚未确认真实传感器三维坐标；不能标为实验复现通过或正式训练数据。

阅读入口：[Markdown报告](../../../docs/成员A_DC16三维几何测点核对与试算_20261120.md)、[离线HTML报告](../../../docs/member_a_dc16_reference_review_20261120.html)（下载后打开，图片已嵌入）及[同步清单](../../../docs/成员A_DC16同步清单_20261120.md)。

geometry_contract.json在首次求解前固定，区分原文尺寸与补充假设。求解器只实现此v1几何；修改JSON并不会自动更改CAD，几何变更必须建立新版本并对应修改构建器。

computed_summary_NOT_VALIDATED.csv记录真实执行的数值结果；candidate_probe_results_NOT_SENSOR_VALIDATION.csv为预先指定的候选点，不冒充真实热电偶。独立原文实验表仍保留在相邻ei230va_darzhanova2023目录，未改写。

完整原始场值在本目录raw_runs/的五个已完成运行目录中：field.npz含网格与温升场，summary.json为运行摘要，geometry_contract.json为冻结几何。细网格另含geometry_octant.brep；中断和导出失败的运行不纳入归档。

NPZ坐标单位m，CAD单位mm；温升单位K。原文实验表与作者计算表仍独立保留在相邻ei230va_darzhanova2023/，不作为求解调参目标。
