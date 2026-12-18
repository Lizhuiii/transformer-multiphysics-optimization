# 论文目录

> **2026-12-18 A后续交接：** 据A提供的本机打包回执，15组Pareto代表方案电磁回算热源包已生成，A已确认发给B。见[交付回执](../data/member_a_pareto15_delivery_receipt_20261218.json)。当前尚未收到这批5份轻量功率/核验文件，未独立复核包内逐组数值；本轮只更新交接状态，第三章Word和Markdown仍保留12月16日已核对版本，收到汇总后同步补入本批电磁结果。B的15组热场及C的最终预测误差不在此次确认范围。

待补：`em_loss_accounting.csv`、`power_handoff.csv`、`collection_report.json`、`handoff_status.json`、`package_record.json`。

成员A（江玉婷）于2026-12-16更新第3章Word与Markdown。保留`COURSE_EM_LOSS50_ASSUMED_V1`五组基准的方程、损耗、空间源、数值筛查及敏感性，补入120组LHS电磁计算与热源导出、114组A/B功率映射核对及单向二维V1交接约定。实验材料标定和热点收敛未通过；本章不包含代理训练、优化或回算结果。

| 文件 | 内容 | 状态 |
|---|---|---|
| [第2章Word](sections/第2章_问题描述与总体方案_江玉婷.docx) | 总体方案与标签条件 | 既有稿，本轮未修改 |
| [第3章Word](sections/第3章_电磁场模型_江玉婷.docx) | 控制方程、弱形式、励磁、损耗、数值检查和交付 | 12页、5表2图、66个原生公式对象；已检查渲染页面；含120/114组交接说明 |
| [第3章Markdown](sections/第3章_电磁场模型_江玉婷.md) | 同步正文及LaTeX公式源 | 当前稿 |
| [第6章Markdown](sections/第6章_数据与代理模型_成员C.md) | 采样、物理特征、纯数据/物理约束MLP框架与合成管线核验 | 初稿（待120组真实标签替换） |
| [第7章Markdown](sections/第7章_多目标优化_成员C.md) | 约束NSGA-II、代表解抽取、回代接口与合成管线核验 | 初稿（待120组真实标签及回代替换） |

新稿图3-1、3-2分别使用`fig_03_14_core_heat_MODEL_ESTIMATE.png`、`fig_03_15_loss_numerics_MODEL_ESTIMATE.png`。文件保留归档序号，文中图号按当前章节编号；不要从旧图表README机械套用编号。

## 2026-12-16 批量交接补充

- 120组LHS电磁计算与热源导出已完成：6组开发试跑、114组扩展批次；6组开发样本不进入最终验证或测试。
- [114组功率映射及核对说明](../data/member_a_power_mapping_20261214/README.md)：总损耗目标采用`P_total_model_W`，热场功率平衡采用`P_loaded_2d_W`；端部铜损单列。B原表`P_total`为二维加载功率别名，不能直接作为全绕组总损耗目标。
- 本轮为第三章及表间功率一致性更新。C仍需核对版本和追溯记录，发布正式数据划分，再开展训练与优化；功率映射通过不等于全部标签验收或物理实验验证。

## 重新生成

在仓库根目录，先准备Python、NumPy、Matplotlib、python-docx及Pandoc：

```bash
python code/plot_member_a_em_release.py
python paper/build_member_a_chapters.py --chapter 3
```

修改正文或图像后需重新生成Word并检查全部页面。第3章读取已提交的数据和图片，不需要重新求解FEMM；原始场损耗重算另需原始归档。

图3-1、3-2及基准损耗表采用既有五组细网格结果；3.11与3.12另补后续120组LHS电磁计算及114组交接核对，不能将基准网格结论外推为114组逐设计网格验收。新总铁损字段不再拆分磁滞/涡流，不能再次叠加FEMM涡流。旧`fem_results.csv`保持历史未标定口径；新结果独立存于[成员A电磁损耗交付](../data/member_a_em_release_20261126/README.md)。章节参考文献在统稿时按全论文规则合并。

[成员A完成说明](../docs/成员A_电磁与损耗任务完成说明_20261126.md)列出文件、假设和后续条件触发的电磁扩样本。只提交一份课程论文，不额外准备答辩PPT。
