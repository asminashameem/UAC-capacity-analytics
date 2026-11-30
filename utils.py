"""Data helpers for the UAC capacity analytics app.

Kept separate from streamlit_app.py so the logic can be tested without a browser.
All files are read from data/processed/ (saved by the notebook).
"""
from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(__file__).resolve().parent / "data" / "processed"

PERIOD_LABELS = {
    "A": "A: Jan 23 - Dec 24",
    "B": "B: Jan - Feb 25",
    "C": "C: Mar - Dec 25",
}
GRANULARITY = ["Daily", "Weekly", "Monthly"]

STOCKS = ["total_load", "in_cbp", "in_hhs", "load_ma14", "volatility_idx"]
FLOWS = ["apprehended", "transferred", "discharged", "net_intake"]


def _flag_to_float(s):
    """True/False/blank text -> 1.0 / 0.0 / NaN."""
    return s.astype(str).str.strip().str.lower().map({"true": 1.0, "false": 0.0})


def load_features(path=None):
    path = Path(path) if path else DATA_DIR / "uac_features.csv"
    df = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index()
    for col in ["backlog_flag", "strain_abs", "relief", "high_abs", "was_missing",
                "flag_transfer_gt_cbp", "flag_discharge_gt_hhs", "any_anomaly"]:
        if col in df.columns:
            df[col] = _flag_to_float(df[col])
    df["period"] = df["regime"].astype(str).str[0].map(PERIOD_LABELS)
    return df


def load_recon():
    return pd.read_csv(DATA_DIR / "reconciliation_monthly.csv", parse_dates=["date"])


def load_windows():
    strain = pd.read_csv(DATA_DIR / "strain_windows.csv", parse_dates=["start", "end"])
    relief = pd.read_csv(DATA_DIR / "relief_windows.csv", parse_dates=["start", "end"])
    return strain, relief


def filter_data(df, start, end, periods=None):
    out = df.loc[pd.Timestamp(start):pd.Timestamp(end)]
    if periods:
        out = out[out["period"].isin(periods)]
    return out


def _resample(df, rule):
    try:
        return df.resample(rule)
    except ValueError:                       # older pandas does not know "ME"
        return df.resample("M" if rule == "ME" else rule)


def aggregate(df, granularity):
    """Stocks = mean level. Flows = mean per reported day. Offset = ratio of totals."""
    if granularity == "Daily":
        out = df[STOCKS + FLOWS].copy()
        out["discharge_offset"] = df["discharged"] / df["transferred"].replace(0, np.nan)
        return out
    rule = {"Weekly": "W", "Monthly": "ME"}[granularity]
    g = _resample(df, rule)
    out = g[STOCKS].mean().join(g[FLOWS].mean())
    out["discharge_offset"] = (g["discharged"].sum(min_count=1)
                               / g["transferred"].sum(min_count=1))
    return out


def high_load_threshold(df_all):
    return float(df_all["total_load"].quantile(0.75))


def kpis(df):
    transfers, discharges = df["transferred"].sum(), df["discharged"].sum()
    flags = df["backlog_flag"].dropna()
    return {
        "latest_date": df.index.max(),
        "latest_load": df["total_load"].iloc[-1],
        "avg_load": df["total_load"].mean(),
        "peak_load": df["total_load"].max(),
        "avg_net_intake": df["net_intake"].mean(),
        "net_intake_total": transfers - discharges,
        "volatility": df["volatility_idx"].mean(),
        "backlog_pct": flags.mean() * 100 if len(flags) else np.nan,
        "offset": discharges / transfers if transfers else np.nan,
        "strain_days": int(df["strain_abs"].sum()),
        "relief_days": int(df["relief"].sum()),
    }


def period_summary(df):
    g = df.groupby("period")
    out = pd.DataFrame({
        "Days": g.size(),
        "Avg total load": g["total_load"].mean(),
        "Peak load": g["total_load"].max(),
        "Avg CBP": g["in_cbp"].mean(),
        "Avg HHS": g["in_hhs"].mean(),
        "Avg apprehended/day": g["apprehended"].mean(),
        "Avg transferred/day": g["transferred"].mean(),
        "Avg discharged/day": g["discharged"].mean(),
        "Net intake/day": g["net_intake"].mean(),
        "Discharge offset": g["discharged"].sum() / g["transferred"].sum(),
        "Volatility": g["volatility_idx"].mean(),
    })
    out["HHS : CBP"] = out["Avg HHS"] / out["Avg CBP"]
    return out.sort_index()


def holt_forecast(series, horizon=8):
    """Damped-trend smoothing on weekly means. Returns None if statsmodels is missing
    or the fit fails. Illustrative only, not a validated forecast."""
    try:
        from statsmodels.tsa.holtwinters import ExponentialSmoothing
        s = series.dropna().asfreq("W")
        if len(s) < 20 or s.isna().any():
            return None
        fit = ExponentialSmoothing(s, trend="add", damped_trend=True).fit()
        return fit.forecast(horizon)
    except Exception:
        return None
