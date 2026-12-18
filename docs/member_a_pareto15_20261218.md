# 成员A：15个Pareto方案的电磁回代（2026-12-18）

## 当前状态与分工

C已在提交`52ee0e764dca78579903120da8aeeb2eb3f9f04d`交付114组课程数据集、代理模型对照及15个待回代方案。A本轮新增独立运行入口和热源交接打包功能，**实际15组FEMM电磁回代尚未运行**。准备输入与程序测试不能替代有限元实算。

| 顺序 | 负责人 | 交付 |
|---|---|---|
| 1 | A 江玉婷 | P_REP01至P_REP15的电磁场、铁损、铜损及逐三角形铁心热源 |
| 2 | B 孙宜瑶 | 接收新源，以冻结的无epsilon、2 mm热场协议计算二维截面温升；保留能量/残差及网格检查 |
| 3 | C 赖钰 | 按sample_id合并A/B实算与预测，完成回代误差、图7-2及第7章结论 |

## Windows操作：只计算15个新方案

1. 在GitHub Desktop选择本仓库和main分支，点击 **Fetch origin**；如出现 **Pull origin**，再点击拉取。已有本地改动时先保留，勿覆盖原114组结果。
2. 点击 **Repository → Show in Explorer**，打开项目根目录。
3. 双击 **run_member_a_pareto15.bat**。在菜单输入 **2** 后按回车，开始或续算15组。
4. 每组核验通过显示`P_REPxx: VERIFIED (n/15)`。查看`results/member_a_pareto15_v1/progress.json`获取已通过、失败、待运行数量。
5. 若窗口显示`PREPARED_NOT_SOLVED`，表示只准备了输入；重新打开菜单选2才会计算。菜单1不求解；按任意键后窗口关闭为正常退出。
6. 中断或失败后先保留日志。重新打开选2会跳过已核验通过项，但不会自动重试失败项；确认原因后选 **3**，重试失败项并归档旧输出。
7. 达到15/15且`collection_report.json`显示`EM_SOURCE_EXPORT_COMPLETE`后，重新打开菜单选 **5**，再次核验并生成交接ZIP。

运行需要本机原有Python 3.10+、NumPy、Matplotlib、pywin32及可由COM调用的FEMM。程序不会安装软件。Linux环境只能准备与检查输入，无法直接使用这个Windows FEMM入口实算。

命令行等价入口（在仓库根目录执行）：

```bat
python code/run_member_a_pareto15.py --prepare-only
python code/run_member_a_pareto15.py --run
python code/run_member_a_pareto15.py --run --retry-failed
python code/run_member_a_pareto15.py --collect-only
python code/run_member_a_pareto15.py --package
```

需要分段运行时，可用`--run --limit 1`先算1组；随后`--run`续算其余。`--limit`只限制本次新增求解数量，已有项仍会核验。

## 输入、协议与结果目录

- 固定读取`data/member_c_v1_delivery_20261218/pareto_backsub_designs.csv`，严格接受15个唯一编号及h_conv=10。输入表、预测表、元数据均与本次C交付的SHA-256核对；变更后必须先评审，不会静默续算。
- 沿用`COURSE_EMTHERMAL_2D_ONEWAY_V1`和`COURSE_EM_LOSS50_ASSUMED_V1`：50 Hz、50 RMS A·turn、副绕组开路、0.12 m深度、细电磁网格、固定电阻率与既有铁损图线处理。不增加温度反馈。
- 原求解和损耗代码未修改，保留旧批次的代码哈希可追溯性。新入口单独检查P_REP编号，物理参数使用既有校验与几何生成函数。
- 所有新结果写到`results/member_a_pareto15_v1/`；不要用`run_member_a_remaining114.bat`运行这15组。
- 每组保存原始FEMM输出、运行记录与哈希；损坏输出会撤销对应热源交付。只有明确重试才将旧尝试归档。
- 采用冻结V1细网格协议，不宣称15组逐设计中/细网格比较、热点收敛或实验验证已完成。

## 交给B的文件

菜单5生成`results/member_a_pareto15_v1/pareto15_EM_handoff.zip`及`package_record.json`（大小、SHA-256）。只有15组全部核验通过才可打包。ZIP含输入、批次与逐组运行记录、功率表、铜源JSON、铁心接口JSON和逐单元NPZ；大体积原始FEMM文件继续留在本机原目录，不包括在交接ZIP中。

`power_handoff.csv`提供按sample_id连接的规范字段：

| 字段 | 含义 |
|---|---|
| P_total_model_W | 铁损+全绕组铜损，含端部，供优化目标比较 |
| P_loaded_2d_W | 铁损+有效段铜损，供二维热场功率平衡 |
| P_cu_end_W | 未加载到二维热场的端部铜损 |
| interface_json / core_npz及各自SHA-256 | 本批相对路径及源文件校验值 |
| delta_T_cross_section_K | 留空，等待B热场实算，不以代理预测冒充 |

遵守恒等式`P_total_model_W = P_loaded_2d_W + P_cu_end_W`。B使用接口中的铁心逐单元源及铜区域源，不把端部功率补进名义二维热载荷。此批只用于优化回代，不自动并入已冻结的训练/测试集。

不必向GitHub上传整个大结果目录。先同步轻量汇总和核验信息，交接ZIP交给B，原始场文件在本机保留；收到实算后再更新完成状态。

## 程序检查与限制

已对全部15个正式参数完成离线输入准备；生成15份细网格任务，实算次数为0。新增测试使用人工构造磁场，仅检查断点续算、输入变更阻断、损坏结果撤销、显式重试归档、功率闭合与打包；不代表真实FEMM结果。

新旧批处理相关回归测试共30项全部通过（`PYTHONPATH=code python -m unittest test_member_a_course_batch test_member_a_remaining test_member_a_pareto15`）。后续已查清并修复历史铜损追溯检查：差异仅为导入重构，五组CSV及源JSON独立重现一致，最大铜损差0 W；保留旧清单与结果，补入精确历史脚本和版本对照。成员A相关63项测试全部通过，见[核查与修复说明](member_a_copper_provenance_fix_20261218.md)。实际15组FEMM回代仍待Windows运行。


## Windows换行兼容修复（2026-12-18）

旧入口把C交付文件的字节哈希直接与Git版本比较。仓库`* text=auto`允许Windows检出为CRLF，因此参数内容不变时也可能报`C delivery changed`。新版只在确认C交付时将CRLF规范化为LF后比对；不忽略空格、BOM、数值、列名、编号或版本变化。运行记录仍保存并严格校验本机文件的原始字节哈希，避免准备后文件变动。

GitHub Desktop拉取最新main后，双击`run_member_a_pareto15.bat`选2即可重试。这个报错发生在准备/计算之前，不代表已经完成或算坏了某一组。无需删除结果目录；若后续提示准备后的代码或输入变化，应保留记录再核查。

新增3项换行与真实参数变更测试；成员A相关测试现为66项全部通过。另将全部三份C交付文件转换为Windows CRLF，实测完成15份输入准备及原始哈希复核，新FEMM求解仍为0。
