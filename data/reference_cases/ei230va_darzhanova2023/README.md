# 230 VA EI 铁心线圈：参考数据准备包

> **DC16进展：** 本目录保留原文实验、作者计算和原待算模板；本组已完成的假设几何试算单独放在[ei230va_dc16_3d_assumed_v1](../ei230va_dc16_3d_assumed_v1/)。尚未通过真实传感器对应的实验验证；下文为参考数据准备说明。

状态：已提取并核对文献数据；本目录不保存本组独立热场求解结果，不是可直接运行的 FEMM 三维模型。

先阅读 docs/成员A_实测参考算例筛选与复现安排_20261120.md。

- experimental_reference.csv：文献实验温升与热源输入。
- author_simulation_NOT_our_results.csv：作者计算结果，不能记作本组结果。
- published_no_load_UP_NOT_material_Bp.csv：特定设备的空载 U-P 表，不能代替材料 B-p 曲线。
- metadata.json：参数来源、已知缺口、预先指定的敏感性方案及用途。
- member_b_results_TEMPLATE.csv：留空的待计算结果表。复制后填写，保留原模板。
- reference_audit_NOT_our_solve.json：默认核验结果，只统计参考数据与作者计算偏差。

核验脚本仅需 Python 标准库；在项目根目录双击 run_member_a_reference_check.bat 或运行 python code/check_ei230va_reference.py。当前包不需要安装 FEMM、COMSOL 或其他 Python 依赖来核对数据。

先跑 DC16，再跑 AC23 的两个预先指定间隙版本。不得用测温结果反向挑选间隙作为“已知真实几何”。所有对照量均是测温点温升，不能替换成最高温度或体平均温度。二维结果只能标注预检查。

文献：Darzhanova, D.; Iatcheva, I. Energies 2023, 16, 4581. DOI:10.3390/en16124581. https://www.mdpi.com/1996-1073/16/12/4581
