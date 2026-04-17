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
 
 
def advanced_kpis(df: pd.DataFrame) -> dict[str, object]:
    """Extra KPIs beyond the basic summary: avg bill, top-party share, etc."""
    if df.empty:
        return {
            "avg_bill_value": 0.0,
            "median_bill_value": 0.0,
            "largest_bill": 0.0,
            "smallest_bill": 0.0,
            "weighted_avg_rate": 0.0,
            "top_party_share_pct": 0.0,
            "top3_party_share_pct": 0.0,
            "active_months": 0,
            "date_min": None,
            "date_max": None,
            "bills_per_month": 0.0,
        }
 
    total_amount = float(df["amount"].sum(skipna=True))
    total_qty = float(df["qty"].sum(skipna=True))
 
    # Top-party share.
    party_sum = df.groupby("party")["amount"].sum().sort_values(ascending=False)
    top_share = (party_sum.iloc[0] / total_amount * 100.0) if total_amount else 0.0
    top3_share = (
        (party_sum.head(3).sum() / total_amount * 100.0) if total_amount else 0.0
    )
 
    # Months active.
    months = df["bill_date"].dropna().dt.to_period("M").nunique()
 
    return {
        "avg_bill_value": float(df["amount"].mean(skipna=True)),
        "median_bill_value": float(df["amount"].median(skipna=True)),
        "largest_bill": float(df["amount"].max(skipna=True)),
        "smallest_bill": float(df["amount"].min(skipna=True)),
        "weighted_avg_rate": (total_amount / total_qty) if total_qty else 0.0,
        "top_party_share_pct": float(top_share),
        "top3_party_share_pct": float(top3_share),
        "active_months": int(months),
        "date_min": df["bill_date"].min(),
        "date_max": df["bill_date"].max(),
        "bills_per_month": (len(df) / months) if months else 0.0,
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
    # Weighted avg rate = total_amount / total_qty (safe div).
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
    # Make year_month a Timestamp for plotting.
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
    """For each quality, summarise rate variation across parties.
 
    Returns one row per quality: min/avg/median/max rate, gap_pct, and the
    parties charging those extremes. Sorted by gap_pct desc so biggest
    price disparities surface first.
    """
    if df.empty:
        return pd.DataFrame(
            columns=[
                "quality",
                "min_rate",
                "avg_rate",
                "median_rate",
                "max_rate",
                "gap_pct",
                "cheapest_party",
                "costliest_party",
                "bill_count",
                "party_count",
            ]
        )
 
    usable = df.dropna(subset=["quality", "rate"])
    usable = usable.loc[usable["rate"] > 0]
    if usable.empty:
        return pd.DataFrame(
            columns=[
                "quality",
                "min_rate",
                "avg_rate",
                "median_rate",
                "max_rate",
                "gap_pct",
                "cheapest_party",
                "costliest_party",
                "bill_count",
                "party_count",
            ]
        )
 
    # Weighted-avg rate per (quality, party) so repeat buys from a party
    # contribute once but weighted by quantity.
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
 
    out = pd.DataFrame(rows).sort_values("gap_pct", ascending=False).reset_index(drop=True)
    return out
 
 
def party_rates_for_quality(df: pd.DataFrame, quality: str) -> pd.DataFrame:
    """Drilldown: per-party rate stats for one quality, cheapest first."""
    if df.empty:
        return pd.DataFrame(
            columns=["party", "min_rate", "avg_rate", "max_rate", "total_qty", "bill_count"]
        )
    sub = df.loc[(df["quality"] == quality) & (df["rate"].notna()) & (df["rate"] > 0)]
    if sub.empty:
        return pd.DataFrame(
            columns=["party", "min_rate", "avg_rate", "max_rate", "total_qty", "bill_count"]
        )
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
    return out[
        ["party", "min_rate", "avg_rate", "max_rate", "total_qty", "bill_count"]
    ].sort_values("avg_rate").reset_index(drop=True)
 
 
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
 
 
def yoy_comparison(df: pd.DataFrame) -> pd.DataFrame:
    """Year-over-year totals and growth %.
 
    One row per fiscal_year with: bills, qty, amount, avg_rate, unique_parties,
    and growth % vs. the previous year (sorted alphabetically, which matches
    FY labels like 23-24 < 24-25 < 25-26).
    """
    cols = [
        "fiscal_year", "bill_count", "total_qty", "total_amount",
        "weighted_avg_rate", "unique_parties", "amount_growth_pct",
        "qty_growth_pct",
    ]
    if df.empty:
        return pd.DataFrame(columns=cols)
 
    agg = (
        df.groupby("fiscal_year")
        .agg(
            bill_count=("amount", "size"),
            total_qty=("qty", "sum"),
            total_amount=("amount", "sum"),
            unique_parties=("party", pd.Series.nunique),
        )
        .reset_index()
        .sort_values("fiscal_year")
    )
    agg["weighted_avg_rate"] = agg.apply(
        lambda r: (r["total_amount"] / r["total_qty"]) if r["total_qty"] else 0.0,
        axis=1,
    )
    agg["amount_growth_pct"] = agg["total_amount"].pct_change() * 100.0
    agg["qty_growth_pct"] = agg["total_qty"].pct_change() * 100.0
    return agg[cols].reset_index(drop=True)
 
 
def pareto_parties(df: pd.DataFrame) -> pd.DataFrame:
    """Cumulative Pareto ranking of parties by amount.
 
    Returns parties sorted by amount desc with cumulative % of total.
    Useful for 80/20 analysis ("N parties drive 80% of spend").
    """
    cols = ["party", "total_amount", "share_pct", "cum_share_pct", "rank"]
    if df.empty:
        return pd.DataFrame(columns=cols)
 
    total = df["amount"].sum()
    p = (
        df.groupby("party")["amount"]
        .sum()
        .sort_values(ascending=False)
        .reset_index()
        .rename(columns={"amount": "total_amount"})
    )
    p["share_pct"] = p["total_amount"] / total * 100.0 if total else 0.0
    p["cum_share_pct"] = p["share_pct"].cumsum()
    p["rank"] = range(1, len(p) + 1)
    return p[cols]
 
 
def pareto_summary(df: pd.DataFrame) -> dict[str, int | float]:
    """How many parties drive 50%, 80%, 90% of total spend?"""
    p = pareto_parties(df)
    if p.empty:
        return {"parties_for_50pct": 0, "parties_for_80pct": 0, "parties_for_90pct": 0}
    return {
        "parties_for_50pct": int((p["cum_share_pct"] <= 50).sum()) + 1
        if (p["cum_share_pct"] >= 50).any() else len(p),
        "parties_for_80pct": int((p["cum_share_pct"] <= 80).sum()) + 1
        if (p["cum_share_pct"] >= 80).any() else len(p),
        "parties_for_90pct": int((p["cum_share_pct"] <= 90).sum()) + 1
        if (p["cum_share_pct"] >= 90).any() else len(p),
    }
 
 
def party_quality_matrix(df: pd.DataFrame, top_parties: int = 15, top_qualities: int = 15) -> pd.DataFrame:
    """Pivot: amount spent per (party × quality), limited to top-N of each.
 
    Row and column ordering is by marginal total desc so the heatmap reads
    top-left = biggest party × biggest quality.
    """
    if df.empty:
        return pd.DataFrame()
 
    party_rank = df.groupby("party")["amount"].sum().sort_values(ascending=False)
    quality_rank = df.groupby("quality")["amount"].sum().sort_values(ascending=False)
 
    top_p = party_rank.head(top_parties).index.tolist()
    top_q = quality_rank.head(top_qualities).index.tolist()
 
    sub = df[df["party"].isin(top_p) & df["quality"].isin(top_q)]
    if sub.empty:
        return pd.DataFrame()
 
    # Use groupby + unstack (more robust than pivot_table across pandas versions).
    grouped = sub.groupby(["party", "quality"])["amount"].sum()
    pivot = grouped.unstack("quality")
    # Ensure every top_p row and top_q col exists, with 0 for missing cells.
    pivot = pivot.reindex(index=top_p, columns=top_q)
    pivot = pivot.where(pivot.notna(), 0.0).astype(float)
    return pivot
 
 
def savings_opportunity(df: pd.DataFrame) -> pd.DataFrame:
    """For each quality, compute potential savings if every party matched the
    cheapest rate for that quality.
 
    savings_qty  = qty bought from *non-cheapest* parties
    actual_spend = what was paid for that qty
    min_spend    = qty * cheapest_rate
    savings      = actual_spend - min_spend (always >= 0)
    """
    cols = [
        "quality", "cheapest_party", "cheapest_rate", "non_min_qty",
        "actual_spend_non_min", "hypothetical_min_spend", "potential_savings",
    ]
    if df.empty:
        return pd.DataFrame(columns=cols)
 
    usable = df.dropna(subset=["quality", "rate", "qty"]).copy()
    usable = usable.loc[(usable["rate"] > 0) & (usable["qty"] > 0)]
    if usable.empty:
        return pd.DataFrame(columns=cols)
 
    # Weighted avg rate per (quality, party).
    grp = (
        usable.groupby(["quality", "party"])
        .agg(total_qty=("qty", "sum"), total_amount=("amount", "sum"))
        .reset_index()
    )
    grp["rate"] = grp.apply(
        lambda r: (r["total_amount"] / r["total_qty"]) if r["total_qty"] else 0.0,
        axis=1,
    )
 
    rows = []
    for quality, sub in grp.groupby("quality"):
        if len(sub) < 2:
            continue  # No alternative party to compare with.
        min_row = sub.loc[sub["rate"].idxmin()]
        cheapest_rate = float(min_row["rate"])
        non_min = sub.loc[sub["party"] != min_row["party"]]
        non_min_qty = float(non_min["total_qty"].sum())
        actual_spend = float(non_min["total_amount"].sum())
        min_spend = non_min_qty * cheapest_rate
        savings = max(actual_spend - min_spend, 0.0)
        rows.append(
            {
                "quality": quality,
                "cheapest_party": min_row["party"],
                "cheapest_rate": cheapest_rate,
                "non_min_qty": non_min_qty,
                "actual_spend_non_min": actual_spend,
                "hypothetical_min_spend": min_spend,
                "potential_savings": savings,
            }
        )
 
    out = pd.DataFrame(rows, columns=cols)
    return out.sort_values("potential_savings", ascending=False).reset_index(drop=True)
 
 
def potential_duplicates(df: pd.DataFrame) -> pd.DataFrame:
    """Flag likely duplicate bills.
 
    Heuristic: same (party, bill_no) OR same (party, bill_date, amount rounded to 0.01)
    appearing more than once.
    """
    if df.empty:
        return df.copy()
 
    tmp = df.copy()
    tmp["_amt_round"] = tmp["amount"].round(2)
 
    # Duplicate bill numbers per party.
    dup_bill = tmp.duplicated(subset=["party", "bill_no"], keep=False) & tmp["bill_no"].notna()
    # Duplicate (party, date, amount).
    dup_sig = tmp.duplicated(subset=["party", "bill_date", "_amt_round"], keep=False)
 
    flag = dup_bill | dup_sig
    out = tmp.loc[flag].sort_values(["party", "bill_no", "bill_date"]).drop(columns=["_amt_round"])
    return out[
        ["fiscal_year", "bill_date", "bill_no", "party", "quality", "qty", "rate", "amount"]
    ].reset_index(drop=True)
 
 
def quality_rate_trend(df: pd.DataFrame) -> pd.DataFrame:
    """Weighted-avg rate per (quality, month) for time-series trend charts.

    Returns columns: quality, year_month, month_start, fiscal_year,
    avg_rate, total_qty, bill_count.
    """
    cols = ["quality", "year_month", "month_start", "fiscal_year",
            "avg_rate", "total_qty", "bill_count"]
    if df.empty or df["bill_date"].isna().all():
        return pd.DataFrame(columns=cols)

    tmp = df.dropna(subset=["bill_date", "quality", "rate"]).copy()
    tmp = tmp.loc[(tmp["rate"] > 0) & (tmp["qty"] > 0)]
    if tmp.empty:
        return pd.DataFrame(columns=cols)

    tmp["year_month"] = tmp["bill_date"].dt.to_period("M")
    grp = (
        tmp.groupby(["quality", "year_month", "fiscal_year"], dropna=True)
        .agg(
            total_amount=("amount", "sum"),
            total_qty=("qty", "sum"),
            bill_count=("rate", "size"),
        )
        .reset_index()
    )
    grp["avg_rate"] = grp.apply(
        lambda r: (r["total_amount"] / r["total_qty"]) if r["total_qty"] else 0.0,
        axis=1,
    )
    grp["month_start"] = grp["year_month"].dt.to_timestamp()
    return grp[cols].sort_values(["quality", "year_month"]).reset_index(drop=True)


def party_ledger(df: pd.DataFrame, party: str) -> pd.DataFrame:
    """All bills for a single party across all fiscal years, newest first."""
    cols = ["fiscal_year", "bill_date", "bill_no", "quality", "qty", "rate", "amount"]
    if df.empty:
        return pd.DataFrame(columns=cols)
    sub = df.loc[df["party"] == party].copy()
    if sub.empty:
        return pd.DataFrame(columns=cols)
    return (
        sub.sort_values(["bill_date", "bill_no"], ascending=[False, False])
        .reset_index(drop=True)[cols]
    )


def top_qualities_by_amount(df: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    """Quick top-N qualities — used for compact overview charts."""
    q = quality_totals(df)
    return q.head(n)
 
 
def format_inr(value: float) -> str:
    """Format a number in Indian currency style: ₹1,23,45,678.90."""
    if value is None or pd.isna(value):
        return ""
    negative = value < 0
    value = abs(float(value))
    whole, frac = f"{value:.2f}".split(".")
    # Indian grouping: last 3 digits, then pairs.
    if len(whole) <= 3:
        grouped = whole
    else:
        last3 = whole[-3:]
        rest = whole[:-3]
        # insert commas every 2 digits from the right in `rest`
        parts = []
        while len(rest) > 2:
            parts.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.insert(0, rest)
        grouped = ",".join(parts) + "," + last3
    formatted = f"\u20b9{grouped}.{frac}"
    return f"-{formatted}" if negative else formatted

