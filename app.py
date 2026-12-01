import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
from data_loader import (
    load_fred,
    load_ticker,
    load_combined,
    load_recessions,
    get_recession_scorecard,
    simulate_projection,
    get_sector_leaderboard,
)

# Make the page use the full browser width so charts have plenty of room
st.set_page_config(page_title="MacroMarket", layout="wide")

st.title("MacroMarket")
st.write("Explore how U.S. economic conditions move alongside the stock market.")

# Dictionaries mapping friendly dropdown labels -> actual file codes
INDICATORS = {
    "Unemployment rate (%)": "UNRATE",
    "Inflation (YoY %)": "CPIAUCSL",
    "Fed interest rate (%)": "FEDFUNDS",
    "Rental vacancy rate (%)": "RRVRUSQ156N",
    "Federal government spending ($B)": "FGEXPND",
}

TICKERS = {
    "S&P 500 (SPY)": "SPY",
    "Financial sector (XLF)": "XLF",
    "Tech sector (XLK)": "XLK",
    "Energy sector (XLE)": "XLE",
    "Real estate sector (XLRE)": "XLRE",
}

# --- SIDEBAR CONTROLS ---
st.sidebar.header("Dashboard Controls")

selected_ind_label = st.sidebar.selectbox("Economic Indicator", list(INDICATORS.keys()))
selected_ticker_label = st.sidebar.selectbox("Market Index / Sector ETF", list(TICKERS.keys()))

ind_code = INDICATORS[selected_ind_label]
ticker_code = TICKERS[selected_ticker_label]

# Load individual, combined, and recession datasets
ind_df = load_fred(ind_code)
ticker_df = load_ticker(ticker_code)
combined_df = load_combined(ind_code, ticker_code)
recessions = load_recessions()

# Year range slider: always 2000 to the latest year in SPY, regardless of selected ticker
max_year = int(load_ticker("SPY")["date"].dt.year.max())

year_range = st.sidebar.slider(
    "Year Range",
    min_value=2000,
    max_value=max_year,
    value=(2005, max_year),
)

# Checkbox to toggle grey recession bands (checked by default)
show_recessions = st.sidebar.checkbox("Show recessions", value=True)

# Filter all DataFrames to keep only rows inside the chosen start and end years
ind_filtered = ind_df[
    (ind_df["date"].dt.year >= year_range[0]) & (ind_df["date"].dt.year <= year_range[1])
]
ticker_filtered = ticker_df[
    (ticker_df["date"].dt.year >= year_range[0]) & (ticker_df["date"].dt.year <= year_range[1])
]
combined_filtered = combined_df[
    (combined_df["date"].dt.year >= year_range[0]) & (combined_df["date"].dt.year <= year_range[1])
]

# --- SIDE-BY-SIDE INDIVIDUAL CHARTS ---
col1, col2 = st.columns(2)

with col1:
    st.subheader(selected_ind_label)
    fig_ind = px.line(
        ind_filtered,
        x="date",
        y="value",
        labels={"date": "Date", "value": selected_ind_label},
    )
    st.plotly_chart(fig_ind, use_container_width=True)

with col2:
    st.subheader(f"{selected_ticker_label} — Closing Price ($)")
    fig_ticker = px.line(
        ticker_filtered,
        x="date",
        y="close",
        labels={"date": "Date", "close": "Close Price ($)"},
    )
    st.plotly_chart(fig_ticker, use_container_width=True)

# --- COMBINED SECTION: ECONOMY VS MARKET ---
st.divider()
st.header("Economy vs Market")

fig_dual = go.Figure()

fig_dual.add_trace(
    go.Scatter(
        x=combined_filtered["date"],
        y=combined_filtered["value"],
        name=selected_ind_label,
        line=dict(color="#1f77b4", width=2),
        yaxis="y1",
    )
)

fig_dual.add_trace(
    go.Scatter(
        x=combined_filtered["date"],
        y=combined_filtered["close"],
        name=f"{selected_ticker_label} ($)",
        line=dict(color="#ff7f0e", width=2),
        yaxis="y2",
    )
)

if show_recessions and not combined_filtered.empty:
    chart_start = combined_filtered["date"].min()
    chart_end = combined_filtered["date"].max()

    for rec_start, rec_end in recessions:
        if rec_end < chart_start or rec_start > chart_end:
            continue

        fig_dual.add_vrect(
            x0=max(rec_start, chart_start),
            x1=min(rec_end, chart_end),
            fillcolor="grey",
            opacity=0.2,
            line_width=0,
        )

fig_dual.update_layout(
    xaxis=dict(title="Date"),
    yaxis=dict(title=selected_ind_label, side="left", showgrid=False),
    yaxis2=dict(title=f"{selected_ticker_label} Close ($)", side="right", overlaying="y", showgrid=False),
    legend=dict(orientation="h", y=1.12),
    hovermode="x unified",
)

st.plotly_chart(fig_dual, use_container_width=True)

corr_levels = combined_filtered["value"].corr(combined_filtered["close"])
corr_changes = combined_filtered["ind_change"].corr(combined_filtered["close_pct_change"])

metric_col1, metric_col2 = st.columns(2)
with metric_col1:
    st.metric(
        label="Correlation (Raw Levels)",
        value=f"{corr_levels:.2f}" if pd.notna(corr_levels) else "N/A",
    )
with metric_col2:
    st.metric(
        label="Correlation (Monthly Changes)",
        value=f"{corr_changes:.2f}" if pd.notna(corr_changes) else "N/A",
    )

st.caption(
    "Raw levels often show a strong correlation simply because both series trend over time, "
    "whereas monthly changes compare percentage-point shifts in rate/index indicators (or % changes in government spending) "
    "against monthly % stock returns to show whether sudden shifts move the market right away."
)

# --- RECESSION SCORECARD SECTION ---
st.divider()
st.header("Recession Scorecard")

recent_recessions = [(s, e) for s, e in recessions if s.year >= 2000]
rec_options = {
    f"{s.strftime('%Y-%m')} to {e.strftime('%Y-%m')}": (s, e)
    for s, e in recent_recessions
}

selected_rec_label = st.selectbox("Select a U.S. Recession (since 2000)", list(rec_options.keys()))
rec_start, rec_end = rec_options[selected_rec_label]

scorecard_df = get_recession_scorecard(rec_start, rec_end, TICKERS)

score_col1, score_col2 = st.columns([1.2, 1])

with score_col1:
    st.subheader("Sector Impact & Recovery")
    display_cols = ["ETF / Index", "Start Price ($)", "Lowest Price ($)", "Drop (%)", "Months to Recover"]
    st.dataframe(scorecard_df[display_cols], use_container_width=True, hide_index=True)

with score_col2:
    st.subheader("Maximum Drop During Recession (%)")
    chart_df = scorecard_df.dropna(subset=["Drop_num"])
    fig_bar = px.bar(
        chart_df,
        x="ETF / Index",
        y="Drop_num",
        labels={"Drop_num": "Drop (%)", "ETF / Index": ""},
        color="Drop_num",
        color_continuous_scale="Reds_r",
    )
    fig_bar.update_layout(coloraxis_showscale=False)
    st.plotly_chart(fig_bar, use_container_width=True)

# --- ILLUSTRATIVE PROJECTION SECTION ---
st.divider()
st.header("Illustrative Projection")

st.caption(
    "Illustrative only. This is not a prediction or financial advice. "
    "It assumes the future behaves like the past."
)

proj_col1, proj_col2 = st.columns(2)
with proj_col1:
    proj_ticker_label = st.selectbox(
        "Ticker to Project",
        list(TICKERS.keys()),
        index=list(TICKERS.keys()).index(selected_ticker_label),
    )
with proj_col2:
    horizon_years = st.radio("Projection Horizon (Years)", [1, 2, 3], index=1, horizontal=True)

proj_ticker_code = TICKERS[proj_ticker_label]
recent_hist, proj_df = simulate_projection(
    proj_ticker_code, year_range[0], year_range[1], horizon_years=horizon_years
)

if recent_hist is None:
    st.warning(
        f"{proj_ticker_label} does not have enough historical data in {year_range[0]}–{year_range[1]} "
        "to run a projection. Try widening the sidebar year range."
    )
else:
    fig_proj = go.Figure()

    fig_proj.add_trace(
        go.Scatter(
            x=recent_hist["date"],
            y=recent_hist["close"],
            name="Last 5 Years (Actual)",
            line=dict(color="#1f77b4", width=2),
        )
    )

    fig_proj.add_trace(
        go.Scatter(
            x=proj_df["date"],
            y=proj_df["p90"],
            name="90th Percentile",
            line=dict(width=0),
            showlegend=False,
        )
    )

    fig_proj.add_trace(
        go.Scatter(
            x=proj_df["date"],
            y=proj_df["p10"],
            name="10th–90th Percentile Range",
            fill="tonexty",
            fillcolor="rgba(255, 127, 14, 0.2)",
            line=dict(width=0),
        )
    )

    fig_proj.add_trace(
        go.Scatter(
            x=proj_df["date"],
            y=proj_df["median"],
            name="Median Simulated Path",
            line=dict(color="#ff7f0e", width=2, dash="dash"),
        )
    )

    fig_proj.update_layout(
        xaxis=dict(title="Date"),
        yaxis=dict(title=f"{proj_ticker_label} Price ($)"),
        legend=dict(orientation="h", y=1.12),
        hovermode="x unified",
    )

    st.plotly_chart(fig_proj, use_container_width=True)

# --- SECTOR LEADERBOARD SECTION ---
st.divider()
st.header(f"Sector Leaderboard ({year_range[0]}–{year_range[1]})")

leaderboard_df = get_sector_leaderboard(year_range[0], year_range[1], TICKERS)

lb_col1, lb_col2 = st.columns([1.3, 1])

with lb_col1:
    st.subheader("Performance Summary")
    lb_display_cols = [
        "ETF / Index",
        "Data Used",
        "Total Return (%)",
        "Max Drawdown (%)",
        "Best Month (%)",
        "Worst Month (%)",
    ]
    st.dataframe(leaderboard_df[lb_display_cols], use_container_width=True, hide_index=True)

with lb_col2:
    st.subheader("Total Return (%) — Best to Worst")
    lb_chart_df = leaderboard_df.dropna(subset=["Total_num"])
    fig_lb = px.bar(
        lb_chart_df,
        x="ETF / Index",
        y="Total_num",
        labels={"Total_num": "Total Return (%)", "ETF / Index": ""},
        color="Total_num",
        color_continuous_scale="Blues",
    )
    fig_lb.update_xaxes(categoryorder="array", categoryarray=lb_chart_df["ETF / Index"].tolist())
    fig_lb.update_layout(coloraxis_showscale=False)
    st.plotly_chart(fig_lb, use_container_width=True)

# --- RAW DATA EXPANDER ---
with st.expander("View Raw Data Tables"):
    table_col1, table_col2 = st.columns(2)
    with table_col1:
        st.write(f"**{selected_ind_label}** ({len(ind_filtered)} rows)")
        st.dataframe(ind_filtered, use_container_width=True)
    with table_col2:
        st.write(f"**{selected_ticker_label}** ({len(ticker_filtered)} rows)")
        st.dataframe(ticker_filtered, use_container_width=True)