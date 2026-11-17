# 成员 A：修正后励磁扫描的运行步骤

本轮只做基准几何的 8 个粗网格励磁工况，用于检查修正后的磁场响应，再讨论工作点。它不会自动更改五组设计样本、选择励磁值或生成最终论文结论。

## 1. 准备电脑

在装有 FEMM 4.2 和 Python 3.10 或更高版本的 Windows 电脑上操作。先打开一次 FEMM，确认可正常启动。在 GitHub Desktop 中拉取最新仓库；也可以下载最新仓库 ZIP 并完整解压。请勿只下载 bat 文件。

在仓库目录的终端中运行：

```powershell
py -3 -m pip install -r requirements.txt
```

若使用 `python` 而非 `py`，下面所有 `py -3` 同样替换为 `python`。如出现 `Invalid class string` 或 `Class not registered`，说明当前电脑的 FEMM COM 接口未注册，请按 FEMM 安装说明修复安装后重试。

## 2. 双击运行

双击仓库根目录的 `run_member_a_sweep.bat`，或运行：

```powershell
py -3 code/run_member_a_sweep.py --run
```

程序依次计算 25、50、100、200、400、600、800、1500 RMS A·turn，使用修正后的峰值电流和每截面完整匝数。运行期间保持窗口打开；求解时间取决于本机环境。某一工况失败后程序停止，保留日志，不会宣布全部完成。

每次运行创建独立的 `results/member_a_sweeps/时间戳/`。该目录原本不得存在，以免读取旧版或上一次求解残留。不同轮次的结果不要手工混合。

## 3. 看什么才算成功

- 控制台显示 `Finished: solved_excitation_checked`。
- `run_status.json` 的 `overall` 为 `solved_excitation_checked`，完成列表含 8 个工况。
- `sweep_summary.csv` 含 8 行磁场、铜损和体积结果。
- 每个 `Mxxxx` 子目录包含 `model.lua`、`model.fem`、`model.ans`、`design.json`、`diagnostics.csv` 和 `fem_results.csv`；各工况的日志在时间戳目录下。

自动检查覆盖版本标记、工况编号、粗网格标记、指定安匝、峰值电流、匝数、频率，以及磁场、铜损和体积的基本一致性。它不代表物理模型已被实验验证，也不替代后续网格收敛与材料参数核对。

本轮没有提供铁损标定参数，所以铁损与总损耗仍应为 `nan`，`valid=0`，温度仍为空。这不等于磁场求解失败，但结果不能作为完整损耗或温度训练标签。

## 4. 把什么发回来

将本次完整的时间戳目录压缩后上传。这样可以核对数值、元数据和原始求解文件。`results/` 默认不提交 GitHub，避免上传大量 FEMM 文件；不要为上传而删除忽略规则。

收到结果后再画新版励磁响应曲线、讨论工作点，随后用选定参数重算 S001–S005、进行粗中细网格验证，并更新论文图表。

## 仅检查脚本生成（不启动 FEMM）

```powershell
py -3 code/run_member_a_sweep.py --prepare-only
```

这种模式显示 `prepared_not_solved`，只生成 Lua 和元数据，不产生真实磁场结果，不能当作上面的求解成功。
