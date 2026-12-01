import pandas as pd
import streamlit as st


@st.cache_data
def load_fred(series_id):
    """Load one FRED CSV from data/, parse dates, and sort chronologically."""
    df = pd.read_csv(f"data/{series_id}.csv")
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date").reset_index(drop=True)

    # CPIAUCSL is a raw price index; convert it to year-over-year % inflation
    if series_id == "CPIAUCSL":
        df["value"] = df["value"].pct_change(periods=12) * 100

    # Drop any missing rows (including the first 12 months created by pct_change)
    df = df.dropna(subset=["value"])
    return df


@st.cache_data
def load_ticker(ticker):
    """Load one Yahoo Finance CSV from data/, parse dates, and sort chronologically."""
    df = pd.read_csv(f"data/{ticker}.csv")
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date").reset_index(drop=True)
    return df


@st.cache_data
def load_combined(series_id, ticker):
    """Align one FRED series and one daily ticker onto matching months."""
    fred_df = load_fred(series_id).copy()
    ticker_df = load_ticker(ticker).copy()

    # 1. Create a 'year_month' key (e.g., 2020-03) for both datasets
    fred_df["year_month"] = fred_df["date"].dt.to_period("M")
    ticker_df["year_month"] = ticker_df["date"].dt.to_period("M")

    # 2. Collapse daily ticker prices down to one row per month (the last trading day's close)
    monthly_ticker = (
        ticker_df.groupby("year_month", as_index=False)
        .agg(date=("date", "max"), close=("close", "last"))
    )

    # 3. Inner merge keeps ONLY months where both datasets have a value (handles quarterly series)
    merged = pd.merge(
        fred_df[["year_month", "value"]],
        monthly_ticker[["year_month", "date", "close"]],
        on="year_month",
        how="inner",
    )

    # 4. Sort chronologically and compute month-over-month % changes for both columns
    merged = merged.sort_values("date").reset_index(drop=True)
    merged["ind_pct_change"] = merged["value"].pct_change() * 100
    merged["close_pct_change"] = merged["close"].pct_change() * 100

    return merged[["date", "value", "close", "ind_pct_change", "close_pct_change"]]


@st.cache_data
def load_recessions():
    """Turn data/USREC.csv (1 = recession, 0 = normal) into a list of (start, end) date tuples."""
    df = load_fred("USREC")

    # Detect transitions: 1 means recession just started, -1 means recession just ended
    df["change"] = df["value"].diff().fillna(df["value"])

    starts = df[df["change"] == 1]["date"].tolist()
    ends = df[df["change"] == -1]["date"].tolist()

    # If the dataset ends while a recession is still ongoing, close it at the final date
    if len(starts) > len(ends):
        ends.append(df["date"].iloc[-1])

    return list(zip(starts, ends))