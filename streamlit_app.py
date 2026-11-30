"""UAC system capacity and care load analytics: Streamlit dashboard.

Run locally:   streamlit run streamlit_app.py
Data comes from data/processed/ (created by the notebook).
"""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import utils

COLORS = {"cbp": "#2E75B6", "hhs": "#1B998B", "load": "#9AA9BC", "navy": "#0B2545",
          "strain": "#D62828", "relief": "#4CAF50", "implied": "#E07A1F",
          "vol": "#6A4C93", "grey": "#888888"}

st.set_page_config(page_title="UAC Capacity Analytics", layout="wide")


# ------------------------------------------------------------------ data
@st.cache_data
def get_features():
    return utils.load_features()


@st.cache_data
def get_recon():
    return utils.load_recon()


@st.cache_data
def get_windows():
    return utils.load_windows()


try:
    df_all = get_features()
    recon = get_recon()
    strain_w, relief_w = get_windows()
except FileNotFoundError as err:
    st.error(f"Data file not found: {err}. Check that the CSV files are in data/processed/.")
    st.stop()

threshold = utils.high_load_threshold(df_all)


# ------------------------------------------------------------------ helpers
def fmt(value, decimals=0, suffix=""):
    if value is None or pd.isna(value):
        return "n/a"
    return f"{value:,.{decimals}f}{suffix}"


def style(fig, title, height=380):
    fig.update_layout(title=title, template="plotly_white", height=height,
                      margin=dict(l=10, r=10, t=60, b=10),
                      legend=dict(orientation="h", y=1.12, x=0))
    return fig


def shade(fig, windows, color, start, end):
    """Light background bands for strain / relief windows that overlap the date range."""
    w = windows[(windows["end"] >= pd.Timestamp(start)) & (windows["start"] <= pd.Timestamp(end))]
    for _, r in w.iterrows():
        fig.add_shape(type="rect", xref="x", yref="paper",
                      x0=r["start"].to_pydatetime(), x1=r["end"].to_pydatetime(),
                      y0=0, y1=1, fillcolor=color, opacity=0.15, line_width=0, layer="below")


def window_table(w, start, end):
    w = w[(w["end"] >= pd.Timestamp(start)) & (w["start"] <= pd.Timestamp(end))].copy()
    w["start"] = w["start"].dt.strftime("%d %b %Y")
    w["end"] = w["end"].dt.strftime("%d %b %Y")
    w["avg_load"] = w["avg_load"].round(0).astype(int)
    w["peak_load"] = w["peak_load"].round(0).astype(int)
    return w.rename(columns={"start": "Start", "end": "End", "days": "Days",
                             "avg_load": "Avg load", "peak_load": "Peak load"})


# ------------------------------------------------------------------ sidebar
st.sidebar.title("Filters")
min_d, max_d = df_all.index.min().date(), df_all.index.max().date()
date_range = st.sidebar.date_input("Date range", value=(min_d, max_d),
                                   min_value=min_d, max_value=max_d)
if isinstance(date_range, (tuple, list)) and len(date_range) == 2:
    start, end = date_range
else:
    st.sidebar.info("Pick an end date to apply the range.")
    start, end = min_d, max_d

period_options = list(utils.PERIOD_LABELS.values())
periods = st.sidebar.multiselect("Period", period_options, default=period_options)
gran = st.sidebar.radio("Time granularity", utils.GRANULARITY, index=2)

st.sidebar.subheader("Chart options")
metrics = st.sidebar.multiselect("Metrics on the load chart",
                                 ["Total load", "HHS care", "CBP custody"],
                                 default=["Total load"])
show_ma = st.sidebar.checkbox("14-day average", value=True)
show_threshold = st.sidebar.checkbox("75th percentile threshold", value=True)
show_windows = st.sidebar.checkbox("Shade strain and relief windows", value=True)
show_forecast = st.sidebar.checkbox("8-week outlook (experimental)", value=False)

df_dates = utils.filter_data(df_all, start, end)          # date filter only
df = utils.filter_data(df_all, start, end, periods)       # date + period filter
if df.empty:
    st.warning("No data for this selection. Widen the date range or pick a period.")
    st.stop()
agg = utils.aggregate(df, gran)

# ------------------------------------------------------------------ header and KPI cards
st.title("System capacity and care load analytics")
st.caption("Unaccompanied children program: CBP custody and HHS care, Jan 2023 to Dec 2025. "
           "Flow measures use reported days only.")

k = utils.kpis(df)
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Total children under care", fmt(k["latest_load"]),
          help=f"Latest day in the selection ({k['latest_date']:%d %b %Y})")
c2.metric("Net intake pressure (per day)", fmt(k["avg_net_intake"], 1),
          help="Transfers minus discharges, mean per reported day")
c3.metric("Care load volatility index", fmt(k["volatility"], 3),
          help="14-day coefficient of variation of total load")
c4.metric("Backlog accumulation rate", fmt(k["backlog_pct"], 1, "%"),
          help="Share of 7-day windows with positive net intake")
c5.metric("Discharge offset ratio", fmt(k["offset"], 2),
          help="Total discharges / total transfers. Above 1 means discharges exceed recorded transfers")

d1, d2, d3, d4 = st.columns(4)
d1.metric("Peak total load", fmt(k["peak_load"]))
d2.metric("Net intake (total)", fmt(k["net_intake_total"]))
d3.metric("Strain days", fmt(k["strain_days"]))
d4.metric("Relief days", fmt(k["relief_days"]))

tab1, tab2, tab3, tab4, tab5 = st.tabs(
    ["System load", "CBP vs HHS", "Net intake & backlog", "Strain & volatility", "Data notes"])

# ------------------------------------------------------------------ tab 1: system load
with tab1:
    if not metrics:
        st.info("Select at least one metric in the sidebar.")
    else:
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        if "Total load" in metrics:
            fig.add_trace(go.Scatter(x=agg.index, y=agg["total_load"], name="Total load",
                                     line=dict(color=COLORS["load"], width=1.8)), secondary_y=False)
            if show_ma:
                fig.add_trace(go.Scatter(x=agg.index, y=agg["load_ma14"], name="14-day average",
                                         line=dict(color=COLORS["navy"], width=2.4)), secondary_y=False)
            if show_threshold:
                fig.add_trace(go.Scatter(x=[agg.index.min(), agg.index.max()], y=[threshold, threshold],
                                         name=f"75th percentile ({threshold:,.0f})", mode="lines",
                                         line=dict(color=COLORS["grey"], width=1.5, dash="dash")),
                              secondary_y=False)
        if "HHS care" in metrics:
            fig.add_trace(go.Scatter(x=agg.index, y=agg["in_hhs"], name="HHS care",
                                     line=dict(color=COLORS["hhs"], width=2)), secondary_y=False)
        if "CBP custody" in metrics:
            fig.add_trace(go.Scatter(x=agg.index, y=agg["in_cbp"], name="CBP custody (right axis)",
                                     line=dict(color=COLORS["cbp"], width=2)), secondary_y=True)
        if show_forecast:
            if pd.Timestamp(end) >= df_all.index.max():
                fc = utils.holt_forecast(df_all["total_load"].resample("W").mean(), 8)
                if fc is not None:
                    fig.add_trace(go.Scatter(x=fc.index, y=fc.values, name="Outlook (experimental)",
                                             mode="lines+markers",
                                             line=dict(color=COLORS["implied"], width=2, dash="dot")),
                                  secondary_y=False)
                else:
                    st.info("The outlook needs the statsmodels package and enough weekly data.")
            else:
                st.info("The outlook only shows when the date range ends on the latest date.")
        if show_windows:
            shade(fig, strain_w, COLORS["strain"], start, end)
            shade(fig, relief_w, COLORS["relief"], start, end)
        fig.update_yaxes(title_text="Children (total load / HHS care)", rangemode="tozero", secondary_y=False)
        fig.update_yaxes(title_text="Children in CBP custody", rangemode="tozero", showgrid=False,
                         visible="CBP custody" in metrics, secondary_y=True)
        st.plotly_chart(style(fig, f"System load ({gran.lower()})", 440))
        st.caption("Red bands: strain windows (load above the 75th percentile and not falling, 7+ days). "
                   "Green bands: relief windows (load down 5% or more over 14 days, 7+ days). "
                   "The outlook is a damped-trend smoothing of weekly load. It has not been validated, "
                   "and the early-2025 break means it should not be read as a projection.")

# ------------------------------------------------------------------ tab 2: CBP vs HHS
with tab2:
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.65, 0.35],
                        vertical_spacing=0.08)
    fig.add_trace(go.Scatter(x=agg.index, y=agg["in_hhs"], name="HHS care",
                             line=dict(color=COLORS["hhs"], width=2.2)), row=1, col=1)
    fig.add_trace(go.Scatter(x=agg.index, y=agg["in_cbp"], name="CBP custody",
                             line=dict(color=COLORS["cbp"], width=2.2)), row=2, col=1)
    fig.update_yaxes(title_text="HHS care", rangemode="tozero", row=1, col=1)
    fig.update_yaxes(title_text="CBP custody", rangemode="tozero", row=2, col=1)
    st.plotly_chart(style(fig, "Children in HHS care and CBP custody (separate scales)", 500))
    st.caption("HHS care is roughly 30 to 80 times larger than CBP custody, so each has its own scale.")

    ps = utils.period_summary(df_dates)
    left, right = st.columns(2)
    with left:
        bars = go.Figure()
        for col, name, colour in [("Avg apprehended/day", "Apprehended", COLORS["cbp"]),
                                  ("Avg transferred/day", "Transferred", COLORS["hhs"]),
                                  ("Avg discharged/day", "Discharged", COLORS["implied"])]:
            bars.add_trace(go.Bar(x=ps.index, y=ps[col], name=name, marker_color=colour,
                                  text=ps[col].round(0), textposition="outside"))
        bars.update_layout(barmode="group")
        st.plotly_chart(style(bars, "Average daily flows by period", 360))
    with right:
        show = ps[["Days", "Avg CBP", "Avg HHS", "HHS : CBP"]].round(0).astype(int)
        st.markdown("**CBP vs HHS by period**")
        st.dataframe(show)

# ------------------------------------------------------------------ tab 3: net intake and backlog
with tab3:
    left, right = st.columns([2, 1])
    with left:
        net = agg["net_intake"]
        fig = go.Figure(go.Bar(x=agg.index, y=net, name="Net intake",
                               marker_color=[COLORS["strain"] if v >= 0 else COLORS["hhs"]
                                             for v in net.fillna(0)]))
        fig.update_yaxes(title_text="Mean net intake per reported day")
        st.plotly_chart(style(fig, f"Net intake ({gran.lower()}): transfers minus discharges", 380))
    with right:
        if pd.isna(k["backlog_pct"]):
            st.info("Not enough reported days to calculate the backlog share.")
        else:
            gauge = go.Figure(go.Indicator(
                mode="gauge+number", value=float(k["backlog_pct"]),
                number={"suffix": "%", "valueformat": ".1f"},
                gauge={"axis": {"range": [0, 100]}, "bar": {"color": COLORS["cbp"]}}))
            st.plotly_chart(style(gauge, "Backlog days (share of 7-day windows)", 380))

    left, right = st.columns([2, 1])
    with left:
        fig = go.Figure()
        fig.add_trace(go.Bar(x=recon["date"], y=recon["actual_change"], name="Actual change in HHS care",
                             marker_color=COLORS["hhs"]))
        fig.add_trace(go.Bar(x=recon["date"], y=recon["implied_change"],
                             name="Implied by transfers - discharges", marker_color=COLORS["implied"]))
        fig.update_layout(barmode="group")
        st.plotly_chart(style(fig, "Actual vs implied monthly change in HHS care (full period)", 380))
    with right:
        ps = utils.period_summary(df_dates)
        fig = go.Figure(go.Bar(x=ps.index, y=ps["Discharge offset"], marker_color=COLORS["cbp"],
                               text=ps["Discharge offset"].round(2), textposition="outside"))
        fig.add_hline(y=1, line_dash="dash", line_color=COLORS["strain"])
        st.plotly_chart(style(fig, "Discharge offset ratio by period", 380))
    st.caption("Before 2025, transfers minus discharges do not explain changes in HHS care "
               "(see the reconciliation chart). Total load is the primary strain measure and net intake "
               "is secondary. The reconciliation chart always shows the full period.")

# ------------------------------------------------------------------ tab 4: strain and volatility
with tab4:
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=agg.index, y=agg["total_load"], name="Total load",
                             line=dict(color=COLORS["load"], width=1.6)))
    fig.add_trace(go.Scatter(x=agg.index, y=agg["load_ma14"], name="14-day average",
                             line=dict(color=COLORS["navy"], width=2.4)))
    fig.add_trace(go.Scatter(x=[agg.index.min(), agg.index.max()], y=[threshold, threshold],
                             mode="lines", name=f"75th percentile ({threshold:,.0f})",
                             line=dict(color=COLORS["grey"], width=1.5, dash="dash")))
    shade(fig, strain_w, COLORS["strain"], start, end)
    shade(fig, relief_w, COLORS["relief"], start, end)
    fig.update_yaxes(rangemode="tozero")
    st.plotly_chart(style(fig, "Total load with strain (red) and relief (green) windows", 400))

    vol = go.Figure(go.Scatter(x=agg.index, y=agg["volatility_idx"], name="Volatility index",
                               line=dict(color=COLORS["vol"], width=2.2)))
    vol.update_yaxes(rangemode="tozero")
    st.plotly_chart(style(vol, "Care load volatility index (14-day coefficient of variation)", 300))
    st.caption("The index rises whenever load moves quickly in either direction, so it reads as instability, "
               "not random noise.")

    left, right = st.columns(2)
    with left:
        st.markdown("**Strain windows (7+ days)**")
        st.dataframe(window_table(strain_w, start, end), hide_index=True)
    with right:
        st.markdown("**Relief windows (7+ days)**")
        st.dataframe(window_table(relief_w, start, end), hide_index=True)

# ------------------------------------------------------------------ tab 5: data notes
with tab5:
    n_days = len(df_all)
    n_blank = int(df_all["was_missing"].sum())
    n_anom = int(df_all["flag_transfer_gt_cbp"].sum()) if "flag_transfer_gt_cbp" in df_all else 0
    st.markdown(f"""
**Data.** {n_days:,} calendar days from {df_all.index.min():%d %b %Y} to {df_all.index.max():%d %b %Y}.
{n_blank:,} days ({n_blank / n_days:.0%}) have no report, mostly Fridays and Saturdays.

**Treatment.** Stock columns (children in CBP custody and in HHS care) were interpolated across gaps.
Flow columns (apprehended, transferred, discharged) were left empty on unreported days, and flow measures
are calculated on reported days only. {n_anom} reported days show more transfers than children in CBP
custody; they are flagged and kept.

**Definitions.**
- Total load = children in CBP custody + children in HHS care.
- Net intake = transfers minus discharges (mean per reported day).
- Backlog accumulation rate = share of 7-day windows with positive net intake.
- Discharge offset ratio = total discharges / total transfers.
- Volatility index = 14-day rolling standard deviation / rolling mean of total load.
- Strain = total load above the 75th percentile and not falling. Relief = load down 5% or more over 14 days.

**Periods.** A: Jan 2023 to Dec 2024. B: Jan to Feb 2025 (transition, 59 days). C: Mar to Dec 2025.

**Limitations.** The data is aggregated, with no age, region or facility detail. Before 2025, recorded
transfers minus discharges do not explain the change in HHS care, so flow indicators should be read with care
for 2023 and 2024.
""")
