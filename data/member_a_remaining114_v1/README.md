# A剩余114组电磁准备

已排除六组已验收试跑；114组输入预检、解析铜损和fine任务已准备。新电磁求解、热场和完整标签均0。

[Windows操作与续算说明](../../docs/成员A_剩余114组电磁批量运行_20261208.md)。根目录双击`run_member_a_remaining114.bat`，先选1只准备；接口确认后再选2运行。

- `remaining_designs.csv`：剩余114组，原120组文件未改。
- `preflight.json`：排除ID、源文件校验及运行条件。
- `copper_analytic.csv`：解析铜损，铁损及温升未计算。
- `prepared_jobs.csv`：114项fine任务，全部尚未求解。
- `preparation_review.json`：可重建的任务输入校验值和23项测试记录。
- `release_manifest.json`：本轮文件校验清单。

未来实际结果位于`results/member_a_remaining114_v1/`，不覆盖6组试跑。fine-only扩样不代表每组都有中细网格比较；数值与物理验证状态分开保留。
