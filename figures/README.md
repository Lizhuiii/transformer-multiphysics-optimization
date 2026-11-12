# 图表目录

本目录保存论文图表和生成脚本。

## 命名规则

```text
fig_章节_序号_内容.png
```

示例：

```text
fig_03_01_geometry.png
fig_05_02_temperature_field.png
fig_07_03_pareto_front.png
```

## 归档要求

- 每张图都要能由脚本重新生成，图中使用的数据必须来自 `data/`。
- 同一张图只保留一个当前版本；旧版本放入 `figures/archive/`，不覆盖历史结果。
- 图中坐标轴、单位、图例和颜色在全文保持一致。
- 论文中使用的最终图由 B 在合并阶段统一检查尺寸、字体和分辨率。

## 当前图

| 文件 | 内容 | 生成脚本 |
|---|---|---|
| `fig_03_01_geometry.png` | 二维铁心、窗口和主副绕组剖面 | `code/plot_geometry.py` |

