import numpy as np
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

    # 4. Sort chronologically and compute monthly changes
    merged = merged.sort_values("date").reset_index(drop=True)

    # Only government spending (FGEXPND) is a dollar level; the other 4 are already percentages
    if series_id == "FGEXPND":
        merged["ind_change"] = merged["value"].pct_change() * 100
    else:
        merged["ind_change"] = merged["value"].diff()

    merged["close_pct_change"] = merged["close"].pct_change() * 100

    return merged[["date", "value", "close", "ind_change", "close_pct_change"]]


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


@st.cache_data
def get_recession_scorecard(rec_start, rec_end, tickers_dict):
    """Calculate max % drop during a recession and months to recover for each ticker."""
    rows = []

    for label, ticker in tickers_dict.items():
        df = load_ticker(ticker)

        # 1. Check if this ETF existed when the recession started (e.g., XLRE starts late 2015)
        if df["date"].min() > rec_start:
            rows.append(
                {
                    "ETF / Index": label,
                    "Start Price ($)": "no data",
                    "Lowest Price ($)": "no data",
                    "Drop (%)": "no data",
                    "Drop_num": None,
                    "Months to Recover": "no data",
                }
            )
            continue

        # 2. Find the closing price on or right before the recession's start date
        before_start = df[df["date"] <= rec_start]
        start_price = before_start["close"].iloc[-1]

        # 3. Slice rows inside the recession window to find the lowest close and its date
        during_rec = df[(df["date"] >= rec_start) & (df["date"] <= rec_end)]
        low_idx = during_rec["close"].idxmin()
        low_price = during_rec.loc[low_idx, "close"]
        low_date = during_rec.loc[low_idx, "date"]

        pct_drop = ((low_price - start_price) / start_price) * 100

        # 4. Look after the bottom date for the first day close >= start_price
        after_low = df[df["date"] > low_date]
        recovered_days = after_low[after_low["close"] >= start_price]

        if recovered_days.empty:
            recovery_str = "not yet recovered"
        else:
            recov_date = recovered_days["date"].iloc[0]
            months = round((recov_date - low_date).days / 30.44)
            unit = "month" if months == 1 else "months"
            recovery_str = f"{months} {unit}"

        rows.append(
            {
                "ETF / Index": label,
                "Start Price ($)": f"${start_price:.2f}",
                "Lowest Price ($)": f"${low_price:.2f}",
                "Drop (%)": f"{pct_drop:.1f}%",
                "Drop_num": round(pct_drop, 1),
                "Months to Recover": recovery_str,
            }
        )

    return pd.DataFrame(rows)


@st.cache_data
def simulate_projection(ticker, start_year, end_year, horizon_years=2, n_sims=500):
    """Run 500 random future price paths based on historical monthly returns."""
    df = load_ticker(ticker).copy()

    # Convert daily prices to month-end closing prices
    df["year_month"] = df["date"].dt.to_period("M")
    monthly = (
        df.groupby("year_month", as_index=False)
        .agg(date=("date", "max"), close=("close", "last"))
        .sort_values("date")
        .reset_index(drop=True)
    )

    # Calculate monthly percentage returns across the full dataset, then filter to selected years
    monthly["ret"] = monthly["close"].pct_change()
    hist_slice = monthly[
        (monthly["date"].dt.year >= start_year) & (monthly["date"].dt.year <= end_year)
    ]
    returns = hist_slice["ret"].dropna().values

    # Guard against empty/short history (e.g., XLRE in 2005–2010)
    if len(returns) < 12:
        return None, None

    # Grab the last 5 years (60 months) of actual prices to plot on the left side of the chart
    recent_history = monthly.tail(60).copy()
    last_price = recent_history["close"].iloc[-1]
    last_date = recent_history["date"].iloc[-1]

    # Fixed random seed so the chart stays identical every time the page reloads
    rng = np.random.default_rng(42)
    n_months = horizon_years * 12

    # Sample random monthly returns (500 simulations x N future months) and compound prices
    sampled_returns = rng.choice(returns, size=(n_sims, n_months), replace=True)
    price_paths = last_price * np.cumprod(1 + sampled_returns, axis=1)

    # Prepend today's starting price (column 0) so the fan connects seamlessly to the real line
    start_col = np.full((n_sims, 1), last_price)
    full_paths = np.hstack([start_col, price_paths])

    # Build future month-end dates starting from the last real date
    future_dates = pd.date_range(start=last_date, periods=n_months + 1, freq="ME")

    # Summarize all 500 paths into 10th percentile (pessimistic), 50th (median), and 90th (optimistic)
    proj_df = pd.DataFrame(
        {
            "date": future_dates,
            "p10": np.percentile(full_paths, 10, axis=0),
            "median": np.percentile(full_paths, 50, axis=0),
            "p90": np.percentile(full_paths, 90, axis=0),
        }
    )

    return recent_history, proj_df


@st.cache_data
def get_sector_leaderboard(start_year, end_year, tickers_dict):
    """Compare total return, max drawdown, best month, and worst month across all tickers."""
    rows = []

    for label, ticker in tickers_dict.items():
        df = load_ticker(ticker)

        # Filter to the selected year range
        sliced = df[
            (df["date"].dt.year >= start_year) & (df["date"].dt.year <= end_year)
        ].copy()

        # Skip safely if the ticker did not exist at all in this range
        if sliced.empty:
            rows.append(
                {
                    "ETF / Index": label,
                    "Data Used": "no data",
                    "Total Return (%)": "no data",
                    "Total_num": None,
                    "Max Drawdown (%)": "no data",
                    "Best Month (%)": "no data",
                    "Worst Month (%)": "no data",
                }
            )
            continue

        # Show exact first and last month used (e.g., "2015-10 → 2026-11")
        first_ym = sliced["date"].min().strftime("%Y-%m")
        last_ym = sliced["date"].max().strftime("%Y-%m")
        data_used = f"{first_ym} → {last_ym}"

        # 1. Total Return (%): first closing price to last closing price in the range
        start_price = sliced["close"].iloc[0]
        end_price = sliced["close"].iloc[-1]
        total_ret = ((end_price - start_price) / start_price) * 100

        # 2. Max Drawdown (%): worst drop from any running peak to a subsequent trough
        running_peak = sliced["close"].cummax()
        drawdowns = ((sliced["close"] - running_peak) / running_peak) * 100
        max_dd = drawdowns.min()

        # 3. Best and Worst Month (%): collapse daily prices to month-end close first
        sliced["year_month"] = sliced["date"].dt.to_period("M")
        monthly_close = sliced.groupby("year_month")["close"].last()
        monthly_rets = monthly_close.pct_change().dropna() * 100

        best_month = monthly_rets.max() if not monthly_rets.empty else 0.0
        worst_month = monthly_rets.min() if not monthly_rets.empty else 0.0

        rows.append(
            {
                "ETF / Index": label,
                "Data Used": data_used,
                "Total Return (%)": f"{total_ret:.1f}%",
                "Total_num": round(total_ret, 1),
                "Max Drawdown (%)": f"{max_dd:.1f}%",
                "Best Month (%)": f"{best_month:.1f}%",
                "Worst Month (%)": f"{worst_month:.1f}%",
            }
        )

    leaderboard_df = pd.DataFrame(rows)
    leaderboard_df = leaderboard_df.sort_values(
        by="Total_num", ascending=False, na_position="last"
    ).reset_index(drop=True)

    return leaderboard_df