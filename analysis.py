"""Pure pandas analyses for the purchase register.

Every function accepts a cleaned DataFrame (from data_loader) and returns a
DataFrame. No Streamlit imports here so these are easy to reuse from a CLI,
Jupyter, or tests.
"""

from __future__ import annotations

import pandas as pd


def kpi_summary(df: pd.DataFrame) -> dict[str, float | int]:
    """Top-line KPIs for the header row of the dashboard."""
    return {
        "bill_count": int(len(df)),
        "total_qty": float(df["qty"].sum(skipna=True)),
        "total_amount": float(df["amount"].sum(skipna=True)),
        "unique_parties": int(df["party"].nunique(dropna=True)),
        "unique_qualities": int(df["quality"].nunique(dropna=True)),
    }


def party_totals(df: pd.DataFrame) -> pd.DataFrame:
    """Total purchases grouped by party, ranked by amount desc."""
    if df.empty:
        return pd.DataFrame(
            columns=["party", "total_qty", "total_amount", "bill_count", "avg_rate"]
        )
    out = (
        df.groupby("party", dropna=True)
        .agg(
            total_qty=("qty", "sum"),
            total_amount=("amount", "sum"),
            bill_count=("amount", "size"),
        )
        .reset_index()
    )
    out["avg_rate"] = out.apply(
        lambda r: (r["total_amount"] / r["total_qty"]) if r["total_qty"] else 0.0,
        axis=1,
    )
    return out.sort_values("total_amount", ascending=False).reset_index(drop=True)


def quality_totals(df: pd.DataFrame) -> pd.DataFrame:
    """Totals and weighted avg rate grouped by fabric quality."""
    if df.empty:
        return pd.DataFrame(
            columns=["quality", "total_qty", "total_amount", "bill_count", "avg_rate"]
        )
    out = (
        df.groupby("quality", dropna=True)
        .agg(
            total_qty=("qty", "sum"),
            total_amount=("amount", "sum"),
            bill_count=("amount", "size"),
        )
        .reset_index()
    )
    out["avg_rate"] = out.apply(
        lambda r: (r["total_amount"] / r["total_qty"]) if r["total_qty"] else 0.0,
        axis=1,
    )
    return out.sort_values("total_amount", ascending=False).reset_index(drop=True)


def monthly_trend(df: pd.DataFrame) -> pd.DataFrame:
    """Qty and amount by calendar month, with fiscal_year retained."""
    if df.empty or df["bill_date"].isna().all():
        return pd.DataFrame(
            columns=["year_month", "fiscal_year", "total_qty", "total_amount", "bill_count"]
        )
    tmp = df.dropna(subset=["bill_date"]).copy()
    tmp["year_month"] = tmp["bill_date"].dt.to_period("M")
    out = (
        tmp.groupby(["year_month", "fiscal_year"], dropna=True)
        .agg(
            total_qty=("qty", "sum"),
            total_amount=("amount", "sum"),
            bill_count=("amount", "size"),
        )
        .reset_index()
        .sort_values("year_month")
    )
    out["month_start"] = out["year_month"].dt.to_timestamp()
    return out.reset_index(drop=True)


def high_value_transactions(df: pd.DataFrame, threshold: float = 100_000.0) -> pd.DataFrame:
    """Individual bills with amount strictly greater than `threshold`."""
    if df.empty:
        return df.copy()
    out = df.loc[df["amount"] > threshold].copy()
    out = out.sort_values("amount", ascending=False).reset_index(drop=True)
    return out[
        ["fiscal_year", "bill_date", "bill_no", "party", "quality", "qty", "rate", "amount"]
    ]


def price_gaps(df: pd.DataFrame) -> pd.DataFrame:
    """For each quality, summarise rate variation across parties."""
    empty_cols = [
        "quality", "min_rate", "avg_rate", "median_rate", "max_rate",
        "gap_pct", "cheapest_party", "costliest_party", "bill_count", "party_count",
    ]
    if df.empty:
        return pd.DataFrame(columns=empty_cols)

    usable = df.dropna(subset=["quality", "rate"])
    usable = usable.loc[usable["rate"] > 0]
    if usable.empty:
        return pd.DataFrame(columns=empty_cols)

    party_rates = (
        usable.groupby(["quality", "party"], dropna=True)
        .apply(
            lambda g: pd.Series(
                {
                    "rate": (g["amount"].sum() / g["qty"].sum())
                    if g["qty"].sum()
                    else g["rate"].mean(),
                    "bill_count": len(g),
                }
            ),
            include_groups=False,
        )
        .reset_index()
    )

    rows = []
    for quality, sub in party_rates.groupby("quality"):
        min_row = sub.loc[sub["rate"].idxmin()]
        max_row = sub.loc[sub["rate"].idxmax()]
        min_rate = float(min_row["rate"])
        max_rate = float(max_row["rate"])
        gap_pct = ((max_rate - min_rate) / min_rate * 100.0) if min_rate else 0.0
        rows.append(
            {
                "quality": quality,
                "min_rate": min_rate,
                "avg_rate": float(sub["rate"].mean()),
                "median_rate": float(sub["rate"].median()),
                "max_rate": max_rate,
                "gap_pct": gap_pct,
                "cheapest_party": min_row["party"],
                "costliest_party": max_row["party"],
                "bill_count": int(sub["bill_count"].sum()),
                "party_count": int(sub["party"].nunique()),
            }
        )

    return pd.DataFrame(rows).sort_values("gap_pct", ascending=False).reset_index(drop=True)


def party_rates_for_quality(df: pd.DataFrame, quality: str) -> pd.DataFrame:
    """Drilldown: per-party rate stats for one quality, cheapest first."""
    cols = ["party", "min_rate", "avg_rate", "max_rate", "total_qty", "bill_count"]
    if df.empty:
        return pd.DataFrame(columns=cols)
    sub = df.loc[(df["quality"] == quality) & (df["rate"].notna()) & (df["rate"] > 0)]
    if sub.empty:
        return pd.DataFrame(columns=cols)
    out = (
        sub.groupby("party")
        .agg(
            min_rate=("rate", "min"),
            max_rate=("rate", "max"),
            total_qty=("qty", "sum"),
            total_amount=("amount", "sum"),
            bill_count=("rate", "size"),
        )
        .reset_index()
    )
    out["avg_rate"] = out.apply(
        lambda r: (r["total_amount"] / r["total_qty"]) if r["total_qty"] else r["min_rate"],
        axis=1,
    )
    return out[cols].sort_values("avg_rate").reset_index(drop=True)


def filter_df(
    df: pd.DataFrame,
    fiscal_years: list[str] | None = None,
    parties: list[str] | None = None,
    qualities: list[str] | None = None,
    date_from: pd.Timestamp | None = None,
    date_to: pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Apply the sidebar filters. Empty/None filters are no-ops."""
    out = df
    if fiscal_years:
        out = out[out["fiscal_year"].isin(fiscal_years)]
    if parties:
        out = out[out["party"].isin(parties)]
    if qualities:
        out = out[out["quality"].isin(qualities)]
    if date_from is not None:
        out = out[out["bill_date"] >= pd.Timestamp(date_from)]
    if date_to is not None:
        out = out[out["bill_date"] <= pd.Timestamp(date_to)]
    return out.reset_index(drop=True)


def format_inr(value: float) -> str:
    """Format a number in Indian currency style: ₹1,23,45,678.90."""
    if value is None or pd.isna(value):
        return ""
    negative = value < 0
    value = abs(float(value))
    whole, frac = f"{value:.2f}".split(".")
    if len(whole) <= 3:
        grouped = whole
    else:
        last3 = whole[-3:]
        rest = whole[:-3]
        parts = []
        while len(rest) > 2:
            parts.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.insert(0, rest)
        grouped = ",".join(parts) + "," + last3
    formatted = f"\u20b9{grouped}.{frac}"
    return f"-{formatted}" if negative else formatted
