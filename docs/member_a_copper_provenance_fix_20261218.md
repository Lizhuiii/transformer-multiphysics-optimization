# 成员A历史铜损哈希问题核查与修复（2026-12-18）

## 结论

此前3项历史交付测试失败有同一个原因：旧`copper_v2_sources.json`锁定的是2026-11-18铜损脚本，检查器却只到当前代码路径寻找相同字节。2026-12-07的一次导入重构改变了脚本哈希，旧检查器不能识别历史版本与当前版本的关系。

对照GitHub历史、匹配原SHA-256、比较语法树，并独立重算S001至S005后，确认这次变更未改变铜损公式、几何、分项功率和热源映射。五行CSV全部字段数值重现，五份热源JSON内容完全一致，最大铜损差为 **0 W**。此次是追溯检查修复，不是求解修正；无需因此重跑原114组。

## 历史证据

| 项目 | 版本或SHA-256 |
|---|---|
| 原脚本提交 | `5cf35f08c705b40bce2f460e92902b41b42ddf9e` |
| 导入重构提交 | `0e089c6787825fb1ea9a583eddce5c69a5d17231` |
| 旧清单中的脚本哈希 | `af68ae2fd54682cd63c2ac09b04685512b87ad13b9fd09a5b285c3d3a402f66f` |
| 当前脚本哈希 | `172d08054fd6b75cb67479d1778ede8d6a4a922660cccbbd493472b5d75dcc49` |

原版本：[GitHub历史脚本](https://github.com/Lizhuiii/transformer-multiphysics-optimization/blob/5cf35f08c705b40bce2f460e92902b41b42ddf9e/code/postprocess_copper_v2.py)。恢复的源码保存为[data/copper_v2_source_20261118.py](../data/copper_v2_source_20261118.py)，其文件字节SHA-256与旧清单严格相同。

实际代码差异仅为：

1. 删除模块顶层的`from run_member_a_mesh_designs import ROOT, load_baseline`。
2. 在铜损脚本本地用`Path(__file__).resolve().parents[1]`定义同一项目根目录；原模块ROOT也使用同一表达式。
3. 将`load_baseline`导入移入`main()`，支持批处理复用铜损函数。

排除上述已确认的导入和ROOT定义后，新旧脚本的完整AST相同；`validate_model`、`winding_loss`、`map_active_regions`、`process`的计算内容未变。所有旧清单中的其他输入哈希及六个输出哈希均匹配。

## 修复方式

- 保留`data/copper_v2_sources.json`及旧铜损CSV、五份源JSON的原始字节，不重写旧哈希。
- 补入精确历史脚本和[版本对照记录](../data/copper_v2_import_refactor_review_20261218.json)。
- 检查器先校验原清单。如果仅铜损脚本不匹配，必须同时满足已知旧/新哈希、历史脚本哈希、版本对照记录和AST等价检查；未评审的新变更仍报错。
- 每次运行检查都用当前`process`重新计算五组，并逐字段比对旧CSV和JSON；不是仅相信对照记录里写了“通过”。
- 检查报告明确限于“历史五组铜损与空气域交付完整性”，不能当作当前整个V1项目的进度报告。
- 当前铜损脚本和原始电磁求解脚本均未改动，不因此改变114组或15组求解代码指纹。

最新[独立检查结果](../data/copper_v2_provenance_check_20261218.json)包含原/现脚本哈希、五组精确重现结果及原有空气域未达判据状态。

## 验证

```bash
python -m unittest discover -s code -p 'test_member_a*.py'
```

**63项全部通过。** 包括此前受阻的3项测试，以及新增的：已核准导入重构和零数值差确认、当前源码被篡改时拒绝、历史源码被篡改时拒绝。原有输出篡改测试继续保留。

实际新增FEMM求解0、热场求解0。完整性通过没有改变原空气域联合1%判据未通过、未做物理实验验证等结论。新15组仍按原安排在Windows执行真实FEMM回代。
