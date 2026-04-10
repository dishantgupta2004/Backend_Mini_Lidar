"""
trainer.py — ML model training and export
==========================================
Extracted training logic for use by both CLI and Streamlit.
"""

import json
from datetime import datetime

import numpy as np
import pandas as pd
from sklearn.preprocessing import PolynomialFeatures
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.ensemble import RandomForestRegressor, GradientBoostingRegressor
from sklearn.model_selection import cross_val_score, KFold
from sklearn.metrics import mean_absolute_error, r2_score
import joblib

from .physics import LOCATION_NAME

NUM_CHANNELS = 2


def train_polynomial(df, order=2):
    """
    Train polynomial regression on calibration data.

    Returns:
        dict with model_data, y_true, y_pred, channel_coeffs
    """
    df = df[df["ref_pm25"] > 0].copy()

    feature_cols = ["filt0", "filt1", "temperature", "humidity"]
    X = df[feature_cols].values
    y = df["ref_pm25"].values

    # Full multivariate model
    poly = PolynomialFeatures(degree=order, include_bias=True)
    X_poly = poly.fit_transform(X)

    model = Ridge(alpha=1.0)
    model.fit(X_poly, y)

    y_pred = model.predict(X_poly)
    mae = mean_absolute_error(y, y_pred)
    r2 = r2_score(y, y_pred)

    # Cross-validation
    n_splits = min(5, len(y))
    cv = KFold(n_splits=n_splits, shuffle=True, random_state=42)
    cv_scores = cross_val_score(model, X_poly, y, cv=cv,
                                scoring="neg_mean_absolute_error")
    cv_mae = -cv_scores.mean()
    cv_std = cv_scores.std()

    # Per-channel 1D polynomials for ESP32
    channel_coeffs = {}
    channel_metrics = {}
    for ch in range(NUM_CHANNELS):
        x_ch = X[:, ch].reshape(-1, 1)
        poly_1d = PolynomialFeatures(degree=order, include_bias=True)
        x_poly = poly_1d.fit_transform(x_ch)

        reg = LinearRegression()
        reg.fit(x_poly, y)

        y_pred_ch = reg.predict(x_poly)
        coeffs = [reg.intercept_] + list(reg.coef_[1:])
        channel_coeffs[ch] = coeffs
        channel_metrics[ch] = {
            "mae": mean_absolute_error(y, y_pred_ch),
            "r2": r2_score(y, y_pred_ch),
        }

    model_data = {
        "type": "polynomial",
        "order": order,
        "channel_coeffs": {str(k): v for k, v in channel_coeffs.items()},
        "full_model_mae": mae,
        "full_model_r2": r2,
        "cv_mae": cv_mae,
        "cv_std": cv_std,
        "n_samples": len(y),
        "location": LOCATION_NAME,
        "trained_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }

    return {
        "model_data": model_data,
        "y_true": y,
        "y_pred": y_pred,
        "channel_coeffs": channel_coeffs,
        "channel_metrics": channel_metrics,
        "mae": mae,
        "r2": r2,
        "cv_mae": cv_mae,
        "cv_std": cv_std,
    }


def train_ensemble(df, method="rf"):
    """
    Train Random Forest or Gradient Boosting.

    Returns:
        dict with model, y_true, y_pred, feature_importances
    """
    df = df[df["ref_pm25"] > 0].copy()

    feature_cols = ["filt0", "filt1", "temperature", "humidity"]
    X = df[feature_cols].values
    y = df["ref_pm25"].values

    if method == "rf":
        model = RandomForestRegressor(
            n_estimators=200, max_depth=15,
            min_samples_leaf=5, random_state=42, n_jobs=-1)
        name = "Random Forest"
    else:
        model = GradientBoostingRegressor(
            n_estimators=300, max_depth=8,
            learning_rate=0.05, random_state=42)
        name = "Gradient Boosting"

    model.fit(X, y)
    y_pred = model.predict(X)
    mae = mean_absolute_error(y, y_pred)
    r2 = r2_score(y, y_pred)

    n_splits = min(5, len(y))
    cv = KFold(n_splits=n_splits, shuffle=True, random_state=42)
    cv_scores = cross_val_score(model, X, y, cv=cv,
                                scoring="neg_mean_absolute_error")

    importances = dict(zip(feature_cols, model.feature_importances_))

    return {
        "model": model,
        "name": name,
        "y_true": y,
        "y_pred": y_pred,
        "mae": mae,
        "r2": r2,
        "cv_mae": -cv_scores.mean(),
        "cv_std": cv_scores.std(),
        "feature_importances": importances,
    }


def generate_serial_commands(model_data):
    """Generate L,ch,c0,c1,... commands for ESP32."""
    coeffs = model_data["channel_coeffs"]
    commands = []
    for ch in range(NUM_CHANNELS):
        ch_coeffs = coeffs[str(ch)]
        vals = ",".join(f"{c:.6f}" for c in ch_coeffs)
        commands.append(f"L,{ch},{vals}")
    return commands


def generate_header_file(model_data):
    """Generate calibration_coeffs.h content as string."""
    coeffs = model_data["channel_coeffs"]
    order = model_data["order"]

    lines = [
        "/**",
        " * calibration_coeffs.h — Auto-generated",
        f" * Location: {LOCATION_NAME}",
        f" * Polynomial order: {order}",
        f" * Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        " */",
        "#ifndef CALIBRATION_COEFFS_H",
        "#define CALIBRATION_COEFFS_H",
        "",
        f"#define CAL_ORDER {order}",
        "",
        f"static const float CAL_COEFFS[{NUM_CHANNELS}][{order + 1}] = {{",
    ]
    for ch in range(NUM_CHANNELS):
        ch_coeffs = coeffs[str(ch)]
        vals = ", ".join(f"{c:12.6f}f" for c in ch_coeffs)
        comma = "," if ch < NUM_CHANNELS - 1 else ""
        lines.append(f"    {{ {vals} }}{comma}  // CH{ch}")
    lines.append("};")
    lines.append("")
    lines.append("#endif")

    return "\n".join(lines)