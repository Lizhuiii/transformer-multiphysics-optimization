# 成员A：6组LHS电磁试跑准备

> **2026-12-08 更新：A六组电磁实算已完成并独立验收。** 12个中/细原场、6份铁心逐单元源和功率账本核对通过；中/细铁损积分差0.118%–0.177%。热场及完整训练标签仍为0。完整原始包为`20261207_192845_509498.zip`，本次GitHub同步验收记录与损耗表，未上传全部原始大文件。以下12月7日内容为准备阶段记录。

模型：`COURSE_EMTHERMAL_2D_ONEWAY_V1`。负责人：江玉婷（A）。日期：2026-12-07。

本目录已完成6组输入冻结、12项中/细网格任务准备，以及6组批准矩形绕组模型的解析铜损计算。**实际新电磁求解为0，铁损和温升尚无新结果；不能把本目录当训练标签或完整热源。**

| 文件 | 用途 |
|---|---|
| `selected_inputs.csv` | 从已选开发试跑复制的6组输入；不更改C的120组候选 |
| `prepared_jobs.csv` | 每组medium/fine任务、便携Lua及设计文件校验值 |
| `preparation_manifest.json` | 源码、冻结参数、输入及生成任务哈希；属于准备记录 |
| `copper_analytic.csv`、`copper/*.json` | 总/有效段/端部铜损与四个绕组块源；铁损为空 |
| `solver_version_review.json` | 同期B新脚本与冻结热数值协议的差异及待复核事项 |
| `environment_review.json` | 实际尝试被本次Linux环境缺少Windows FEMM阻断的记录 |
| `release_manifest.json` | 本轮上传文件校验清单 |

12份便携Lua/设计文件可由准备命令重建，未将空任务目录或大型原场上传。`prepared_jobs.csv`校验值指向可重建输入，不表示存在已求解的`.ans`。

```bash
python code/run_member_a_course_batch.py --prepare-only --run-dir results/member_a_course_em/prepare_check
```

该命令要求新目录，防止覆盖前次结果。Python模块导入延迟改动只解除旧批次目录依赖，未改旧铜损公式或铁损算法。

## 在现有Windows FEMM电脑运行

更新仓库后，双击根目录的`run_member_a_course_pilot.bat`。脚本优先使用`python`，再尝试`py -3`；需要Python 3.10+、numpy、matplotlib、pywin32以及已安装的FEMM COM。依赖缺失会显示具体安装命令，不会把准备完成当作求解成功。

等价命令：

```bash
python code/run_member_a_course_batch.py --run
```

实际结果进入`results/member_a_course_em/<时间戳>/`。该入口只运行A的电磁与损耗，不运行B的热场或C的训练。每次采用新目录，运行期间不要手动操作FEMM。

## 结果验收和交接

运行先保存源码/输入哈希、实际命令、有效几何和工况，再对每个网格保存`.fem/.ans`、原始导出、日志与`run_record.json`。求解后核对50 RMS A·turn、50 Hz、开路副绕组、完整N匝、原网格连接、原场、核心体积和几何。

按原三角形重建P1复磁密，沿用原曲线内插和端点归一B²+B⁴估计；0–2.1 T代理范围外拒绝，不钳位，不重复添加FEMM涡流损耗。新设计中/细铁损积分差≤1%且材料一致后，才输出fine原三角形源。

成功批次应同时满足：`collection_report.json`为`EM_SOURCE_EXPORT_COMPLETE`、`EM_sources_exported=6`，每个ID均有`em_sources/<ID>_MODEL_ESTIMATE.json`和`em_sources/fields/<ID>_core_MODEL_ESTIMATE.npz`。完整热标签仍为0，须由B完成同ID热场并经过共同约定检查。

若部分失败，请保留整个时间戳目录，不覆盖、不补零、不把旧结果改名。可在源码/输入未变时重做接收检查：

```bash
python code/run_member_a_course_batch.py --collect-only --run-dir results/member_a_course_em/实际时间戳
```

重新检查发现原场变化或缺失，会撤销该批次先前导出的对应热源。只有本入口实际记录的求解能被接收；手动运行Lua而无运行记录，不会被自动当作有完整来源的成功批次。

B需接收整个通过核验的时间戳目录，保持`copper`、`em_sources`、原场、运行记录的相对关系，并将其热场入口扩展到LHS ID。**不得把当前解析铜损单独作为完整源启动正式标签计算。** C仍按统一约定准备接入。

[操作与A章节补充](../../docs/成员A_六组电磁试跑准备与运行_20261207.md) · [统一约定](../../docs/课程模型_统一计算与标签约定_江玉婷_20261207.md)

## 同期版本提示

同步前主分支已合入C代码及B第4/5章v3。B热脚本另加入ceil前`1e-12`容差，和冻结的无ε协议有差异。旧五组场保持不变；用当前新热脚本运行`check_course_model_oneway.py`会被版本检查拦截，这是预期保护。B须保留冻结实现，或给新实现定义数值版本并补对照后再接新热场。A的电磁入口不依赖B热脚本，不受此差异阻断。详见`solver_version_review.json`。
