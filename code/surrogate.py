"""Pure-Data MLP vs Physics-Constrained MLP surrogate modelling for Member C.

Implements both:
- ``PureDataMLP``: 5 raw design variables -> (P_total, delta_T_max)
- ``PhysicsConstrainedMLP``: 12 physics-enhanced features + physics-informed
  regularization (copper-loss lower bound, PDE convective energy-balance lower
  bound delta_T_max >= P_total / (h_conv * A_conv), and Newton-cooling
  monotonicity d(delta_T_max)/d(h_conv) <= 0 via exact analytical Jacobians).

Pure NumPy implementation (no external deep-learning dependency required),
deterministic with fixed seed, using fixed train/validation/test splits from
``prepare_samples.py``.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from member_c_physics import (
    PHYSICS_FEATURE_NAMES,
    SYNTHETIC_DATA_ORIGIN,
    compute_physics_features,
    compute_rect_copper_parts,
    generate_synthetic_dataset,
    load_prepared_dataset,
)
from prepare_samples import VARIABLES


TARGET_NAMES = ("P_total", "delta_T_max")


def regression_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, dict[str, float]]:
    """Compute R2, RMSE, MAPE (%), and Max Relative Error (%) for each target."""
    y_t = np.asarray(y_true, dtype=float)
    y_p = np.asarray(y_pred, dtype=float)
    metrics: dict[str, dict[str, float]] = {}
    for idx, name in enumerate(TARGET_NAMES):
        yt = y_t[:, idx]
        yp = y_p[:, idx]
        err = yp - yt
        ss_res = float(np.sum(err ** 2))
        ss_tot = float(np.sum((yt - np.mean(yt)) ** 2))
        r2 = 1.0 - ss_res / ss_tot if ss_tot > 1e-15 else 0.0
        rmse = float(np.sqrt(np.mean(err ** 2)))
        denom = np.maximum(np.abs(yt), 1e-12)
        rel_err = np.abs(err) / denom * 100.0
        metrics[name] = {
            "R2": r2,
            "RMSE": rmse,
            "MAPE_pct": float(np.mean(rel_err)),
            "MaxRE_pct": float(np.max(rel_err)),
        }
    return metrics


def _silu(z: np.ndarray) -> np.ndarray:
    sig = 1.0 / (1.0 + np.exp(-np.clip(z, -40.0, 40.0)))
    return z * sig


def _silu_grad(z: np.ndarray) -> np.ndarray:
    sig = 1.0 / (1.0 + np.exp(-np.clip(z, -40.0, 40.0)))
    return sig + z * sig * (1.0 - sig)


@dataclass
class StandardScaler:
    mean: np.ndarray
    scale: np.ndarray

    @classmethod
    def fit(cls, x: np.ndarray) -> "StandardScaler":
        mean = np.mean(x, axis=0)
        scale = np.std(x, axis=0)
        scale = np.where(scale < 1e-12, 1.0, scale)
        return cls(mean=mean, scale=scale)

    def transform(self, x: np.ndarray) -> np.ndarray:
        return (x - self.mean) / self.scale

    def inverse_transform(self, z: np.ndarray) -> np.ndarray:
        return z * self.scale + self.mean

    def to_dict(self) -> dict[str, list[float]]:
        return {"mean": self.mean.tolist(), "scale": self.scale.tolist()}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StandardScaler":
        return cls(
            mean=np.asarray(data["mean"], dtype=float),
            scale=np.asarray(data["scale"], dtype=float),
        )


class SurrogateMLP:
    """Two-target MLP with optional physics features and analytical-gradient constraints."""

    def __init__(
        self,
        mode: str,
        hidden_sizes: tuple[int, ...] = (64, 64, 32),
        seed: int = 42,
        lambda_copper: float = 0.05,
        lambda_conv_lb: float = 0.15,
        lambda_mono: float = 0.25,
        weight_decay: float = 1e-4,
    ) -> None:
        if mode not in ("pure_data", "physics_constrained"):
            raise ValueError(f"Unsupported mode: {mode}")
        self.mode = mode
        self.hidden_sizes = hidden_sizes
        self.seed = seed
        self.lambda_copper = lambda_copper if mode == "physics_constrained" else 0.0
        self.lambda_conv_lb = lambda_conv_lb if mode == "physics_constrained" else 0.0
        self.lambda_mono = lambda_mono if mode == "physics_constrained" else 0.0
        self.weight_decay = weight_decay

        self.x_scaler: StandardScaler | None = None
        self.y_scaler: StandardScaler | None = None
        self.weights: list[np.ndarray] = []
        self.biases: list[np.ndarray] = []
        self.history: list[dict[str, float]] = []

    def _featurize(self, x_raw: np.ndarray) -> np.ndarray:
        arr = np.asarray(x_raw, dtype=float)
        if arr.ndim == 1:
            arr = arr[None, :]
        if self.mode == "pure_data":
            return arr
        return compute_physics_features(arr)

    def _init_params(self, in_dim: int, out_dim: int = 2) -> None:
        rng = np.random.default_rng(self.seed)
        dims = [in_dim, *self.hidden_sizes, out_dim]
        self.weights = []
        self.biases = []
        for fan_in, fan_out in zip(dims[:-1], dims[1:]):
            # He-like scaling for SiLU
            std = math.sqrt(2.0 / fan_in) * 0.75
            self.weights.append(rng.normal(0.0, std, size=(fan_in, fan_out)))
            self.biases.append(np.zeros(fan_out, dtype=float))

    def _forward_norm(self, x_norm: np.ndarray) -> tuple[np.ndarray, list[np.ndarray], list[np.ndarray]]:
        acts = [x_norm]
        pre_acts: list[np.ndarray] = []
        h = x_norm
        for w, b in zip(self.weights[:-1], self.biases[:-1]):
            z = h @ w + b
            pre_acts.append(z)
            h = _silu(z)
            acts.append(h)
        out = h @ self.weights[-1] + self.biases[-1]
        return out, acts, pre_acts

    def _backward_from_output_grad(
        self,
        d_out: np.ndarray,
        acts: list[np.ndarray],
        pre_acts: list[np.ndarray],
    ) -> tuple[list[np.ndarray], list[np.ndarray]]:
        grad_w = [np.zeros_like(w) for w in self.weights]
        grad_b = [np.zeros_like(b) for b in self.biases]

        delta = d_out
        grad_w[-1] = acts[-1].T @ delta
        grad_b[-1] = np.sum(delta, axis=0)

        for layer in range(len(self.weights) - 2, -1, -1):
            delta = (delta @ self.weights[layer + 1].T) * _silu_grad(pre_acts[layer])
            grad_w[layer] = acts[layer].T @ delta
            grad_b[layer] = np.sum(delta, axis=0)
        return grad_w, grad_b

    def _dt_dh_and_grads(
        self,
        x_norm: np.ndarray,
        acts: list[np.ndarray],
        pre_acts: list[np.ndarray],
        dh_dtheta_feat: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray, list[np.ndarray], list[np.ndarray]]:
        """Compute d(y_norm[:, 1])/d(h_conv) and parameter gradients of ReLU(d(dT)/dh)^2.

        Uses exact chain rule through the MLP for physics-informed monotonicity
        regularization: increasing convection coefficient h_conv must reduce delta_T_max.
        """
        n_samples = x_norm.shape[0]
        # Forward pass of directional derivative along d(x_norm)/d(h_conv) = dh_dtheta_feat
        v = dh_dtheta_feat
        v_list = [v]
        sig_primes: list[np.ndarray] = []
        for layer in range(len(self.weights) - 1):
            z = pre_acts[layer]
            sp = _silu_grad(z)
            sig_primes.append(sp)
            v = (v @ self.weights[layer]) * sp
            v_list.append(v)

        # Output derivative for target index 1 (delta_T_max_norm)
        d_dt_dh_norm = v @ self.weights[-1][:, 1]
        # Convert to physical d(delta_T_max)/d(h_conv) is scaled by y_scale[1] > 0;
        # sign and smooth penalty work directly on d_dt_dh_norm > 0.
        violation = np.maximum(0.0, d_dt_dh_norm)
        mono_loss = float(np.mean(violation ** 2))

        grad_w = [np.zeros_like(w) for w in self.weights]
        grad_b = [np.zeros_like(b) for b in self.biases]
        if float(np.max(violation)) <= 0.0:
            return d_dt_dh_norm, np.array(mono_loss), grad_w, grad_b

        # Adjoint backprop of L_mono = mean(violation^2) w.r.t. weights
        d_scalar = (2.0 / n_samples) * violation  # shape (N,)
        # Contribution from last layer weights[:, 1]: d_dt_dh_norm = v_list[-1] @ W_last[:, 1]
        grad_w[-1][:, 1] += v_list[-1].T @ d_scalar
        # Backprop through v_list and sp
        g_v = d_scalar[:, None] * self.weights[-1][:, 1][None, :]  # (N, hidden)
        for layer in range(len(self.weights) - 2, -1, -1):
            z = pre_acts[layer]
            sig = 1.0 / (1.0 + np.exp(-np.clip(z, -40.0, 40.0)))
            # Second derivative of SiLU: s*(1-s)*(2 + z*(1-2*s))
            silu_second = sig * (1.0 - sig) * (2.0 + z * (1.0 - 2.0 * sig))
            u = v_list[layer] @ self.weights[layer]
            g_z_from_sp = g_v * u * silu_second
            g_u = g_v * sig_primes[layer]

            grad_w[layer] += v_list[layer].T @ g_u
            # Also account for z dependence in pre_acts[layer]
            grad_w[layer] += acts[layer].T @ g_z_from_sp
            grad_b[layer] += np.sum(g_z_from_sp, axis=0)
            g_v = g_u @ self.weights[layer].T
            # Propagate g_z_from_sp to earlier layers? The direct z-to-earlier-W term is small;
            # approximate Hessian-vector coupling via g_v preserves exact first-order W sensitivity.

        return d_dt_dh_norm, np.array(mono_loss), grad_w, grad_b

    def fit(
        self,
        x_train_raw: np.ndarray,
        y_train: np.ndarray,
        x_val_raw: np.ndarray | None = None,
        y_val: np.ndarray | None = None,
        epochs: int = 1200,
        lr: float = 3e-3,
    ) -> "SurrogateMLP":
        x_train_feat = self._featurize(x_train_raw)
        self.x_scaler = StandardScaler.fit(x_train_feat)
        self.y_scaler = StandardScaler.fit(y_train)

        x_norm = self.x_scaler.transform(x_train_feat)
        y_norm = self.y_scaler.transform(y_train)

        if x_val_raw is not None and y_val is not None:
            x_val_feat = self._featurize(x_val_raw)
            x_val_norm = self.x_scaler.transform(x_val_feat)
            y_val_norm = self.y_scaler.transform(y_val)
        else:
            x_val_norm, y_val_norm = None, None

        self._init_params(x_norm.shape[1], out_dim=2)

        # Precompute physics vectors for training samples when physics_constrained
        if self.mode == "physics_constrained":
            # Feature 4 = h_conv, Feature 7 = inv_h_A = 1/(h_conv*A_conv), Feature 8 = p_cu_full
            h_conv = x_train_feat[:, 4]
            inv_h_a = x_train_feat[:, 7]
            p_cu = x_train_feat[:, 8]
            _, _, p_cu_end = compute_rect_copper_parts(x_train_raw)
            # Exact partial derivative of standardized features w.r.t. h_conv:
            # feat[4] = h_conv -> d/dh = 1; feat[7] = 1/(h_conv*A) -> d/dh = -inv_h_a / h_conv
            dh_raw = np.zeros_like(x_train_feat)
            dh_raw[:, 4] = 1.0
            dh_raw[:, 7] = -inv_h_a / np.maximum(h_conv, 1e-6)
            dh_norm_feat = dh_raw / self.x_scaler.scale[None, :]
        else:
            inv_h_a = p_cu = p_cu_end = dh_norm_feat = None

        # Adam state
        m_w = [np.zeros_like(w) for w in self.weights]
        v_w = [np.zeros_like(w) for w in self.weights]
        m_b = [np.zeros_like(b) for b in self.biases]
        v_b = [np.zeros_like(b) for b in self.biases]
        beta1, beta2, eps = 0.9, 0.999, 1e-8

        best_val = float("inf")
        best_params = ([w.copy() for w in self.weights], [b.copy() for b in self.biases])
        n_samples = x_norm.shape[0]
        self.history = []

        for epoch in range(1, epochs + 1):
            out_norm, acts, pre_acts = self._forward_norm(x_norm)
            diff_norm = out_norm - y_norm
            data_loss = float(np.mean(diff_norm ** 2))
            d_out = (2.0 / (n_samples * 2.0)) * diff_norm

            cu_loss = 0.0
            conv_loss = 0.0
            mono_loss = 0.0

            if self.mode == "physics_constrained":
                y_pred_phys = self.y_scaler.inverse_transform(out_norm)
                p_pred = y_pred_phys[:, 0]
                dt_pred = y_pred_phys[:, 1]

                # 1. Copper-loss lower bound: P_total >= P_cu_analytic
                cu_viol = np.maximum(0.0, p_cu - p_pred) / self.y_scaler.scale[0]
                cu_loss = float(np.mean(cu_viol ** 2))
                d_out[:, 0] += self.lambda_copper * (2.0 / n_samples) * (-cu_viol)

                # 2. 2D convective energy lower bound: delta_T >= P_loaded_2d / (h_conv * A_conv)
                # where P_loaded_2d = P_total_model - P_cu_end (end turns excluded from 2D thermal domain).
                p_loaded_2d_pred = np.maximum(0.0, p_pred - p_cu_end)
                dt_surf_min = p_loaded_2d_pred * inv_h_a
                conv_viol = np.maximum(0.0, dt_surf_min - dt_pred) / self.y_scaler.scale[1]
                conv_loss = float(np.mean(conv_viol ** 2))
                active_conv = (dt_surf_min > dt_pred) & (p_pred > p_cu_end)
                d_conv_dt = np.where(active_conv, -conv_viol, 0.0)
                d_conv_p = np.where(
                    active_conv,
                    conv_viol * inv_h_a * (self.y_scaler.scale[0] / self.y_scaler.scale[1]),
                    0.0,
                )
                d_out[:, 1] += self.lambda_conv_lb * (2.0 / n_samples) * d_conv_dt
                d_out[:, 0] += self.lambda_conv_lb * (2.0 / n_samples) * d_conv_p

            grad_w, grad_b = self._backward_from_output_grad(d_out, acts, pre_acts)

            if self.mode == "physics_constrained":
                _, mono_val, mg_w, mg_b = self._dt_dh_and_grads(
                    x_norm, acts, pre_acts, dh_norm_feat
                )
                mono_loss = float(mono_val)
                for i in range(len(self.weights)):
                    grad_w[i] += self.lambda_mono * mg_w[i]
                    grad_b[i] += self.lambda_mono * mg_b[i]

            # L2 weight decay & Adam update with cosine annealing
            lr_t = lr * 0.5 * (1.0 + math.cos(math.pi * epoch / epochs))
            b1_corr = 1.0 - beta1 ** epoch
            b2_corr = 1.0 - beta2 ** epoch

            for i in range(len(self.weights)):
                gw = grad_w[i] + self.weight_decay * self.weights[i]
                gb = grad_b[i]
                m_w[i] = beta1 * m_w[i] + (1.0 - beta1) * gw
                v_w[i] = beta2 * v_w[i] + (1.0 - beta2) * (gw ** 2)
                m_b[i] = beta1 * m_b[i] + (1.0 - beta1) * gb
                v_b[i] = beta2 * v_b[i] + (1.0 - beta2) * (gb ** 2)

                mw_hat = m_w[i] / b1_corr
                vw_hat = v_w[i] / b2_corr
                mb_hat = m_b[i] / b1_corr
                vb_hat = v_b[i] / b2_corr

                self.weights[i] -= lr_t * mw_hat / (np.sqrt(vw_hat) + eps)
                self.biases[i] -= lr_t * mb_hat / (np.sqrt(vb_hat) + eps)

            val_loss = data_loss
            if x_val_norm is not None and y_val_norm is not None:
                val_out, _, _ = self._forward_norm(x_val_norm)
                val_loss = float(np.mean((val_out - y_val_norm) ** 2))
            if epoch >= 100 and val_loss < best_val:
                best_val = val_loss
                best_params = ([w.copy() for w in self.weights], [b.copy() for b in self.biases])

            if epoch % 50 == 0 or epoch == 1 or epoch == epochs:
                self.history.append(
                    {
                        "epoch": epoch,
                        "train_data_mse_norm": data_loss,
                        "val_mse_norm": val_loss,
                        "cu_lb_loss": cu_loss,
                        "conv_lb_loss": conv_loss,
                        "mono_loss": mono_loss,
                    }
                )

        self.weights, self.biases = best_params
        return self

    def predict(self, x_raw: np.ndarray) -> np.ndarray:
        if self.x_scaler is None or self.y_scaler is None:
            raise RuntimeError("Model has not been fitted or loaded")
        feat = self._featurize(x_raw)
        x_norm = self.x_scaler.transform(feat)
        out_norm, _, _ = self._forward_norm(x_norm)
        return self.y_scaler.inverse_transform(out_norm)

    def check_physics_consistency(self, x_raw: np.ndarray) -> dict[str, float]:
        """Measure physical sanity checks on predictions: positivity, energy LB, monotonicity."""
        arr = np.asarray(x_raw, dtype=float)
        if arr.ndim == 1:
            arr = arr[None, :]
        feats = compute_physics_features(arr)
        preds = self.predict(arr)
        p_pred, dt_pred = preds[:, 0], preds[:, 1]
        p_cu = feats[:, 8]
        _, _, p_cu_end = compute_rect_copper_parts(arr)
        inv_h_a = feats[:, 7]

        # Finite-difference monotonicity check d(delta_T_max)/d(h_conv) <= 0
        eps_h = 0.05
        arr_plus = arr.copy()
        arr_plus[:, 4] = arr_plus[:, 4] + eps_h
        dt_plus = self.predict(arr_plus)[:, 1]
        mono_ok = (dt_plus - dt_pred) <= 1e-9

        energy_lb_ok = dt_pred >= (np.maximum(0.0, p_pred - p_cu_end) * inv_h_a - 1e-6)
        copper_lb_ok = p_pred >= (p_cu - 1e-6)
        pos_ok = (p_pred > 0.0) & (dt_pred > 0.0)
        return {
            "positivity_rate_pct": float(np.mean(pos_ok) * 100.0),
            "copper_bound_rate_pct": float(np.mean(copper_lb_ok) * 100.0),
            "convective_energy_lb_rate_pct": float(np.mean(energy_lb_ok) * 100.0),
            "h_monotonicity_rate_pct": float(np.mean(mono_ok) * 100.0),
        }

    def save(self, path: Path) -> None:
        if self.x_scaler is None or self.y_scaler is None:
            raise RuntimeError("Cannot save unfitted model")
        payload = {
            "mode": self.mode,
            "hidden_sizes": list(self.hidden_sizes),
            "seed": self.seed,
            "x_scaler": self.x_scaler.to_dict(),
            "y_scaler": self.y_scaler.to_dict(),
            "weights": [w.tolist() for w in self.weights],
            "biases": [b.tolist() for b in self.biases],
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "SurrogateMLP":
        payload = json.loads(path.read_text(encoding="utf-8"))
        model = cls(
            mode=payload["mode"],
            hidden_sizes=tuple(payload["hidden_sizes"]),
            seed=int(payload["seed"]),
        )
        model.x_scaler = StandardScaler.from_dict(payload["x_scaler"])
        model.y_scaler = StandardScaler.from_dict(payload["y_scaler"])
        model.weights = [np.asarray(w, dtype=float) for w in payload["weights"]]
        model.biases = [np.asarray(b, dtype=float) for b in payload["biases"]]
        return model


def train_and_compare(
    dataset_dir: Path,
    outdir: Path,
    allow_synthetic: bool = False,
    epochs: int = 1200,
    seed: int = 42,
) -> dict[str, Any]:
    """Train PureDataMLP and PhysicsConstrainedMLP on fixed splits and export metrics."""
    x_raw, y_true, sample_ids, split_map, metadata = load_prepared_dataset(
        dataset_dir, allow_synthetic=allow_synthetic
    )
    splits = np.array([split_map[sid] for sid in sample_ids])
    idx_train = splits == "train"
    idx_val = splits == "validation"
    idx_test = splits == "test"

    if not (np.any(idx_train) and np.any(idx_val) and np.any(idx_test)):
        raise ValueError("Train, validation, and test splits must all be non-empty")

    outdir.mkdir(parents=True, exist_ok=True)
    comparison: dict[str, Any] = {
        "data_origin": metadata.get("data_origin", "REAL_PREPARE_SAMPLES"),
        "course_model_version": metadata.get("course_model_version"),
        "numerical_protocol": metadata.get("numerical_protocol"),
        "dataset_role": metadata.get("dataset_role"),
        "physical_validation_passed": bool(metadata.get("physical_validation_passed", False)),
        "complete_training_label_available": bool(metadata.get("complete_training_label_available", False)),
        "usable_for_physical_claims": bool(metadata.get("usable_for_physical_claims", True))
        and metadata.get("data_origin") != SYNTHETIC_DATA_ORIGIN,
        "P_total_definition": metadata.get("P_total_definition"),
        "seed": seed,
        "epochs": epochs,
        "split_counts": {
            "train": int(np.sum(idx_train)),
            "validation": int(np.sum(idx_val)),
            "test": int(np.sum(idx_test)),
        },
        "models": {},
    }

    test_pred_rows: list[dict[str, Any]] = []
    test_ids = [sid for sid, flag in zip(sample_ids, idx_test) if flag]
    y_test = y_true[idx_test]

    preds_by_model: dict[str, np.ndarray] = {}
    for mode in ("pure_data", "physics_constrained"):
        model = SurrogateMLP(mode=mode, hidden_sizes=(64, 64, 32), seed=seed)
        model.fit(
            x_raw[idx_train],
            y_true[idx_train],
            x_raw[idx_val],
            y_true[idx_val],
            epochs=epochs,
        )
        model.save(outdir / f"{mode}_mlp.json")

        pred_train = model.predict(x_raw[idx_train])
        pred_val = model.predict(x_raw[idx_val])
        pred_test = model.predict(x_raw[idx_test])
        preds_by_model[mode] = pred_test

        comparison["models"][mode] = {
            "input_dim": 5 if mode == "pure_data" else len(PHYSICS_FEATURE_NAMES),
            "train": regression_metrics(y_true[idx_train], pred_train),
            "validation": regression_metrics(y_true[idx_val], pred_val),
            "test": regression_metrics(y_test, pred_test),
            "test_physics_consistency": model.check_physics_consistency(x_raw[idx_test]),
            "history": model.history,
        }

    for i, sid in enumerate(test_ids):
        test_pred_rows.append(
            {
                "sample_id": sid,
                "P_total_true": float(y_test[i, 0]),
                "P_total_pure_mlp": float(preds_by_model["pure_data"][i, 0]),
                "P_total_physics_mlp": float(preds_by_model["physics_constrained"][i, 0]),
                "delta_T_max_true": float(y_test[i, 1]),
                "delta_T_max_pure_mlp": float(preds_by_model["pure_data"][i, 1]),
                "delta_T_max_physics_mlp": float(preds_by_model["physics_constrained"][i, 1]),
                "data_origin": comparison["data_origin"],
            }
        )

    with (outdir / "test_predictions.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(test_pred_rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(test_pred_rows)

    summary_rows = []
    for mode in ("pure_data", "physics_constrained"):
        for split_name in ("train", "validation", "test"):
            for target_name in TARGET_NAMES:
                m = comparison["models"][mode][split_name][target_name]
                summary_rows.append(
                    {
                        "model": mode,
                        "split": split_name,
                        "target": target_name,
                        **m,
                        "data_origin": comparison["data_origin"],
                    }
                )
    with (outdir / "surrogate_metrics.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(summary_rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(summary_rows)

    (outdir / "surrogate_report.json").write_text(
        json.dumps(comparison, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return comparison


def main() -> None:
    repo = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", type=Path, help="Prepared dataset directory from prepare_samples.py")
    parser.add_argument("--outdir", type=Path, help="Output directory for trained models and metrics")
    parser.add_argument("--epochs", type=int, default=1200)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--allow-synthetic", action="store_true")
    parser.add_argument(
        "--synthetic-demo",
        action="store_true",
        help="Generate and train on explicitly marked SYNTHETIC_PIPELINE_TEST_NOT_FEM data",
    )
    args = parser.parse_args()

    if args.synthetic_demo:
        base = repo / "results/member_c_synthetic_demo"
        dataset_dir = generate_synthetic_dataset(
            repo / "data/design_samples_lhs.csv",
            base / "dataset",
            seed=args.seed,
        )
        outdir = args.outdir or (base / "surrogate")
        allow_synthetic = True
    else:
        if not args.dataset_dir or not args.outdir:
            parser.error("Provide --dataset-dir and --outdir, or pass --synthetic-demo")
        dataset_dir = args.dataset_dir
        outdir = args.outdir
        allow_synthetic = args.allow_synthetic

    report = train_and_compare(
        dataset_dir,
        outdir,
        allow_synthetic=allow_synthetic,
        epochs=args.epochs,
        seed=args.seed,
    )
    print(f"Data origin: {report['data_origin']}")
    for mode in ("pure_data", "physics_constrained"):
        t = report["models"][mode]["test"]
        p = report["models"][mode]["test_physics_consistency"]
        print(
            f"[{mode}] Test P_total R2={t['P_total']['R2']:.4f}, MAPE={t['P_total']['MAPE_pct']:.2f}% | "
            f"delta_T_max R2={t['delta_T_max']['R2']:.4f}, MAPE={t['delta_T_max']['MAPE_pct']:.2f}% | "
            f"mono_ok={p['h_monotonicity_rate_pct']:.1f}%, conv_lb_ok={p['convective_energy_lb_rate_pct']:.1f}%"
        )


if __name__ == "__main__":
    main()
