import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
from data_loader import load_fred, load_ticker, load_combined, load_recessions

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

# Year range slider
min_year = int(ticker_df["date"].dt.year.min())
max_year = int(ticker_df["date"].dt.year.max())

year_range = st.sidebar.slider(
    "Year Range",
    min_value=min_year,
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

# Left axis trace: Economic Indicator
fig_dual.add_trace(
    go.Scatter(
        x=combined_filtered["date"],
        y=combined_filtered["value"],
        name=selected_ind_label,
        line=dict(color="#1f77b4", width=2),
        yaxis="y1",
    )
)

# Right axis trace: Ticker Month-End Close
fig_dual.add_trace(
    go.Scatter(
        x=combined_filtered["date"],
        y=combined_filtered["close"],
        name=f"{selected_ticker_label} ($)",
        line=dict(color="#ff7f0e", width=2),
        yaxis="y2",
    )
)

# Add grey shaded vertical bands for recessions that fall inside the visible chart range
if show_recessions and not combined_filtered.empty:
    chart_start = combined_filtered["date"].min()
    chart_end = combined_filtered["date"].max()

    for rec_start, rec_end in recessions:
        # Skip recessions completely outside the selected year slider
        if rec_end < chart_start or rec_start > chart_end:
            continue

        fig_dual.add_vrect(
            x0=max(rec_start, chart_start),  # Trim left edge if recession started earlier
            x1=min(rec_end, chart_end),      # Trim right edge if recession ended later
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

# Calculate correlations on raw levels and on monthly % changes
corr_levels = combined_filtered["value"].corr(combined_filtered["close"])
corr_pct = combined_filtered["ind_pct_change"].corr(combined_filtered["close_pct_change"])

metric_col1, metric_col2 = st.columns(2)
with metric_col1:
    st.metric(
        label="Correlation (Raw Levels)",
        value=f"{corr_levels:.2f}" if pd.notna(corr_levels) else "N/A",
    )
with metric_col2:
    st.metric(
        label="Correlation (Monthly % Changes)",
        value=f"{corr_pct:.2f}" if pd.notna(corr_pct) else "N/A",
    )

st.caption(
    "Raw levels often show a strong correlation simply because both series grow over time (a spurious trend), "
    "whereas monthly % changes measure whether sudden shifts in the indicator actually move the market in the same month."
)

# --- RAW DATA EXPANDER ---
with st.expander("View Raw Data Tables"):
    table_col1, table_col2 = st.columns(2)
    with table_col1:
        st.write(f"**{selected_ind_label}** ({len(ind_filtered)} rows)")
        st.dataframe(ind_filtered, use_container_width=True)
    with table_col2:
        st.write(f"**{selected_ticker_label}** ({len(ticker_filtered)} rows)")
        st.dataframe(ticker_filtered, use_container_width=True)