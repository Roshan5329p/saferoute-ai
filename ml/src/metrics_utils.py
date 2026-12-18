"""Shared calibration, Brier score, and fatal false-negative metrics for SafeRoute AI ML."""

from __future__ import annotations

from typing import Any, Dict

import numpy as np


def compute_multiclass_brier(y_true: np.ndarray, y_prob: np.ndarray, num_classes: int = 3) -> float:
    one_hot = np.eye(num_classes, dtype=float)[y_true]
    return round(float(np.mean(np.sum((y_prob - one_hot) ** 2, axis=1))), 4)


def compute_top_label_ece(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 10) -> float:
    confidences = np.max(y_prob, axis=1)
    predictions = np.argmax(y_prob, axis=1)
    accuracies = (predictions == y_true).astype(float)

    bin_edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = max(len(y_true), 1)
    for idx in range(n_bins):
        lo, hi = bin_edges[idx], bin_edges[idx + 1]
        mask = (confidences >= lo) & (confidences <= hi if idx == n_bins - 1 else confidences < hi)
        if not np.any(mask):
            continue
        bin_acc = float(np.mean(accuracies[mask]))
        bin_conf = float(np.mean(confidences[mask]))
        ece += (np.sum(mask) / n) * abs(bin_acc - bin_conf)
    return round(float(ece), 4)


def fatal_false_negative_breakdown(y_true: np.ndarray, y_pred: np.ndarray) -> Dict[str, Any]:
    fatal_mask = y_true == 2
    total_fatal = int(np.sum(fatal_mask))
    if total_fatal == 0:
        return {
            "fatal_support": 0,
            "fatal_true_positive": 0,
            "fatal_predicted_low": 0,
            "fatal_predicted_medium": 0,
            "fatal_missed_total": 0,
            "fatal_missed_rate": 0.0,
        }
    tp = int(np.sum(fatal_mask & (y_pred == 2)))
    pred_low = int(np.sum(fatal_mask & (y_pred == 0)))
    pred_med = int(np.sum(fatal_mask & (y_pred == 1)))
    missed = pred_low + pred_med
    return {
        "fatal_support": total_fatal,
        "fatal_true_positive": tp,
        "fatal_predicted_low": pred_low,
        "fatal_predicted_medium": pred_med,
        "fatal_missed_total": missed,
        "fatal_missed_rate": round(missed / total_fatal, 4),
    }
