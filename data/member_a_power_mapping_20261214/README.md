# 成员A：114组总损耗与二维加载功率核对（2026-12-14）

负责人：江玉婷（A）。本轮只核对现有CSV与整理接口，无新增FEMM或热场求解。

## 当前交付与结论

A的120组电磁计算与热源导出已完成。B的114组单向固定损耗热场及核验表已由PR #10合入main。新增[power_mapping_114.csv](power_mapping_114.csv)按sample_id连接A损耗账本与B最高温升表，提供冻结课程约定中的明确目标字段。

本轮核对的源版本为main提交20b6febeb258a8ddaf60509273e926def8cc79d0。原始A/B文件保持不变。

## 字段映射

| 新字段 | 来源与定义 | 用途 |
| --- | --- | --- |
| P_total_model_W | A的P_total_MODEL_ESTIMATE_W = 铁损 + 全绕组铜损 | 总损耗优化目标，W |
| P_loaded_2d_W | B的Q_loaded_W，与A的P_mapped_2D_MODEL_ESTIMATE_W核对 | 热场功率平衡，W |
| P_core_model_W | A的P_core_MODEL_ESTIMATE_W | 课程模型铁损，W |
| P_cu_full_W | A同名列 | 全绕组铜损，W |
| P_cu_active_W | A同名列 | 有效段铜损，W |
| P_cu_end_W | A的P_cu_end_unmapped_W | 端部铜损，W |
| delta_T_cross_section_K | B的delta_T_max | 二维截面最高温升目标，K |
| T_max_cross_section_C | B的T_max | 最高温度展示值，℃ |
| h_conv_W_m2K | B同名列，保留每组实际条件 | 训练情景输入，主优化固定10 |

必须满足：P_total_model_W = P_loaded_2d_W + P_cu_end_W。

B原标签的P_total是Q_loaded_W的接口别名，不含端部铜损，不能直接替代总损耗优化目标。新表故意不设置含糊的P_total列。C适配旧接口时，应显式选择P_total_model_W，并保证热平衡使用P_loaded_2d_W。

## 逐组核对结果

- A账本114行、B标签114行，sample_id各自唯一且集合完全一致。
- 排除的6组开发样本为LHS009、LHS082、LHS083、LHS086、LHS095、LHS114，与120候选扣除开发样本一致。
- A二维功率与B加载功率最大绝对差：2.842170943040401e-14 W。
- A/B铁损最大绝对差：1.4210854715202004e-14 W。
- A/B有效段铜损最大绝对差：6.938893903907228e-18 W。
- 总损耗减二维加载功率再减端部铜损的最大绝对残差：2.878947080731109e-14 W。
- T_max - 20 - delta_T_max的最大绝对残差：7.105427357601002e-15 K。
- 上述功率差逐行以1e-10 W绝对容差检查，温度关系以1e-8 K绝对容差检查，全部通过。
- 端部铜损范围：0.009210928746866121–0.10554313870923229 W。若误把二维加载功率当总损耗，最大相对漏计约0.117916%，仍须按定义修正。
- B的114组acceptance_status均PASS，温度反馈、物理验证、完整训练标签标记均为False。

B的能量与网格核验表已作汇总检查：114行PASS，4/2 mm最高温升差最大0.05795570654302159%，能量相对不平衡最大4.161631155568417e-12，线性相对残差最大4.6086177218036534e-11。上述是已提交数值与表间关系核对，不替代逐场重算、原始输出哈希核验或物理实验。

## 追溯入口

- [A损耗账本](../../results/member_a_remaining114_v1/em_loss_accounting.csv)
- [B最高温升标签](../member_b_v1_delivery_20261210/v1_max_temperature_labels_114.csv)
- [B能量与网格核验](../member_b_v1_delivery_20261210/v1_energy_mesh_verification_114.csv)
- [B运行索引](../member_b_v1_delivery_20261210/v1_run_manifest_114.csv)
- [冻结课程约定](../course_model_oneway_v1/contract.json)
- [B单向V1说明](../member_b_v1_delivery_20261210/README.md)

## 数据准入及后续分工

新表power_mapping_check_passed=true只表示本轮功率映射检查通过。course_dataset_admission_status=PENDING_C_VERSION_AND_PROVENANCE_REVIEW，complete_training_label_available=false，physical_validation_passed=false，temperature_feedback_enabled=false。本轮不发布正式训练集，也不改变C的real-data准入规则。

| 负责人 | 下一步 |
| --- | --- |
| A 江玉婷 | 本轮已交付损耗字段映射与表间核对。后续按C选出的典型优化设计负责电磁回算，维护第二/三章模型与损耗口径 |
| B 孙宜瑶 | 保留114组原始热场、运行清单与哈希记录，配合核对数值协议和条件；第四/五章按单向V1整理。无需为主线补做Picard |
| C 赖钰 | 连接结构参数和明确目标字段，核对fine元数据、热网格/映射版本、输入输出追溯、准入与排除原因，发布版本化课程数据集和固定划分，再开展对照训练与优化 |

正式训练必须使用单独的课程模型准入记录，实验验证标记保持独立。不要通过把旧标记整体改true来绕过核验。原6组开发样本不可进入最终验证或测试；相同结构的换热情景及重复网格需保持同组。标准化仅在训练分区拟合。

主优化固定h=10，四个结构变量参与优化。代理优化结果仍需A/B数值回算。温度反馈分析保留在补充目录，不与V1主线混合。

## 第三章可用的口径补充

本研究将损耗优化目标与二维热载荷分别记录。全绕组模型总损耗包含铁心损耗、有效段铜损和端部铜损；二维热场仅加载铁心及有效段绕组热源。114组汇总结果按设计编号交叉核对后，两模块加载功率一致至浮点精度。后续代理模型以全绕组模型总损耗和二维截面最高温升为目标，端部损耗保留于账本且不移入名义二维热域。该处理维持单向固定损耗V1的研究范围。
