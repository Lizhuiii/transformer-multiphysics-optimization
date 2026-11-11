"""二维稳态导热和铜损反馈演示。运行：python thermal_demo.py"""
import csv
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from scipy.sparse import lil_matrix
from scipy.sparse.linalg import factorized


def solve(n, h, feedback=True):
    length, depth, k = 0.12, 0.04, 4.0  # m, m, W/(m K)
    step = length / n
    # 外表面对流与边界半单元导热串联
    boundary_g = step * depth / (step / (2 * k) + 1 / h)
    internal_g = k * depth
    axis = (np.arange(n) + 0.5) * step
    x, y = np.meshgrid(axis, axis)
    winding = (abs(x - 0.06) < 0.03) & (abs(y - 0.06) < 0.02)
    core = (abs(x - 0.06) < 0.04) & (abs(y - 0.09) < 0.01)
    # 示范区域均匀分配基准损耗，细化网格时保持区域总功率
    p_cu = winding.ravel() * (8.0 / winding.sum())
    p_core = core.ravel() * (2.0 / core.sum())
    matrix = lil_matrix((n * n, n * n))
    surface_g = np.zeros(n * n)
    for row in range(n):
        for col in range(n):
            cell = row * n + col
            for dr, dc in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                rr, cc = row + dr, col + dc
                if 0 <= rr < n and 0 <= cc < n:
                    matrix[cell, rr * n + cc] = -internal_g
                    matrix[cell, cell] += internal_g
                else:
                    surface_g[cell] += boundary_g
                    matrix[cell, cell] += boundary_g

    linear_solve = factorized(matrix.tocsc())
    theta = np.zeros(n * n)  # 相对 20 °C 的温升，K
    alpha = 0.00393 if feedback else 0.0
    history = []
    for iteration in range(1, 301):
        heat = p_core + p_cu * (1 + alpha * theta)
        candidate = linear_solve(heat)
        residual = np.max(abs(candidate - theta))
        history.append((iteration, residual))
        if residual < 1e-7:
            theta = candidate
            break
        theta += 0.7 * (candidate - theta)
    else:
        raise RuntimeError("Picard 迭代未收敛")
    # 按最终温度重新计算铜损，并与外边界散热独立核对
    generated = (p_core + p_cu * (1 + alpha * theta)).sum()
    rejected = surface_g @ theta
    return theta.reshape(n, n), history, generated, rejected, length


def main():
    out = Path("thermal_output")
    out.mkdir(exist_ok=True)
    cases = [(20, 12, True), (40, 12, True), (80, 12, True),
             (40, 8, True), (40, 16, True), (40, 12, False)]
    with (out / "summary.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["n", "h_W_m2K", "feedback", "iterations", "T_max_C",
                         "T_avg_C", "Q_gen_W", "Q_out_W", "balance_error_pct"])
        for n, h, feedback in cases:
            theta, history, generated, rejected, length = solve(n, h, feedback)
            error = 100 * abs(generated - rejected) / generated
            assert error < 0.001
            writer.writerow([n, h, int(feedback), len(history), 20 + theta.max(),
                             20 + theta.mean(), generated, rejected, error])
            if (n, h, feedback) == (40, 12, True):
                fig, ax = plt.subplots(layout="constrained")
                field = ax.imshow(theta + 20, origin="lower", cmap="inferno",
                                  extent=(0, length * 1000, 0, length * 1000))
                ax.set(xlabel="x (mm)", ylabel="y (mm)")
                fig.colorbar(field, label="Temperature (°C)")
                fig.savefig(out / "temperature.png", dpi=180)
                plt.close(fig)
                fig, ax = plt.subplots(layout="constrained")
                it, residual = zip(*history)
                ax.semilogy(it, residual, "o-", markersize=3)
                ax.set(xlabel="Picard iteration", ylabel="Fixed-point residual (K)")
                fig.savefig(out / "convergence.png", dpi=180)
                plt.close(fig)
                with (out / "convergence.csv").open("w", newline="") as log:
                    log_writer = csv.writer(log)
                    log_writer.writerow(["iteration", "residual_K"])
                    log_writer.writerows(history)
    print((out / "summary.csv").read_text())


if __name__ == "__main__":
    main()
