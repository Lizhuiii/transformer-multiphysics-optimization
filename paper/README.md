# 论文目录

成员A（江玉婷）本轮完成电磁与损耗的第3章交付。版本`COURSE_EM_LOSS50_ASSUMED_V1`，包含五组课程模型铁损、铜损、总损耗、原三角形空间源、数值筛查及假设敏感性。实验材料标定和热点收敛未通过；本章无温度、耦合或优化结果。

| 文件 | 内容 | 状态 |
|---|---|---|
| [第2章Word](sections/第2章_问题描述与总体方案_江玉婷.docx) | 总体方案与标签条件 | 既有稿，本轮未修改 |
| [第3章Word](sections/第3章_电磁场模型_江玉婷.docx) | 控制方程、弱形式、励磁、损耗、数值检查和交付 | 11页、5表2图；原生可编辑公式；逐页检查 |
| [第3章Markdown](sections/第3章_电磁场模型_江玉婷.md) | 同步正文及LaTeX公式源 | 当前稿 |
| [第6章Markdown](sections/第6章_数据与代理模型_成员C.md) | 采样、物理特征、纯数据/物理约束MLP框架与合成管线核验 | 初稿（待120组真实标签替换） |
| [第7章Markdown](sections/第7章_多目标优化_成员C.md) | 约束NSGA-II、代表解抽取、回代接口与合成管线核验 | 初稿（待120组真实标签及回代替换） |

新稿图3-1、3-2分别使用`fig_03_14_core_heat_MODEL_ESTIMATE.png`、`fig_03_15_loss_numerics_MODEL_ESTIMATE.png`。文件保留归档序号，文中图号按当前章节编号；不要从旧图表README机械套用编号。

## 重新生成

在仓库根目录，先准备Python、NumPy、Matplotlib、python-docx及Pandoc：

```bash
python code/plot_member_a_em_release.py
python paper/build_member_a_chapters.py --chapter 3
```

修改正文或图像后需重新生成Word并检查全部页面。第3章读取已提交的数据和图片，不需要重新求解FEMM；原始场损耗重算另需原始归档。

正文与数据采用同一批五组细网格结果。新总铁损字段不再拆分磁滞/涡流，不能再次叠加FEMM涡流。旧`fem_results.csv`保持历史未标定口径；新结果独立存于[成员A电磁损耗交付](../data/member_a_em_release_20261126/README.md)。章节参考文献在统稿时按全论文规则合并。

[成员A完成说明](../docs/成员A_电磁与损耗任务完成说明_20261126.md)列出文件、假设和后续条件触发的电磁扩样本。只提交一份课程论文，不额外准备答辩PPT。
