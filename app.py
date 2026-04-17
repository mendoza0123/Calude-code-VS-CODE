"""Streamlit dashboard for the purchase-register CSV analysis tool.
 
Run with:
    streamlit run app.py
"""
 
from __future__ import annotations
 
from io import BytesIO
 
import pandas as pd
import plotly.express as px
import streamlit as st
 
import analysis
import data_loader
from data_loader import CANONICAL_FIELDS
 
 
# --------------------------------------------------------------------------- #
# Page config & cached helpers
# --------------------------------------------------------------------------- #
 
st.set_page_config(
    page_title="Purchase Register Analyzer",
    page_icon="\U0001F4CA",
    layout="wide",
)
 
 
@st.cache_data(show_spinner=False)
def _read_csv_cached(file_bytes: bytes, name: str) -> pd.DataFrame:
    """Parse uploaded CSV bytes; cached by content hash."""
    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            return pd.read_csv(BytesIO(file_bytes), encoding=encoding, dtype=str)
        except UnicodeDecodeError:
            continue
    return pd.read_csv(BytesIO(file_bytes), dtype=str)
 
 
def _build_excel_report(tables: dict[str, pd.DataFrame]) -> bytes:
    """Write every analysis table into a single xlsx file in memory."""
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        for sheet_name, df in tables.items():
            safe = sheet_name[:31]  # Excel sheet name length limit
            if df.empty:
                pd.DataFrame({"note": ["(no data)"]}).to_excel(
                    writer, sheet_name=safe, index=False
                )
            else:
                df.to_excel(writer, sheet_name=safe, index=False)
    return buf.getvalue()
 
 
# --------------------------------------------------------------------------- #
# Sidebar — uploads, column mapping, filters
# --------------------------------------------------------------------------- #
 
st.sidebar.title("\U0001F4C2 Data")
 
YEAR_SLOTS = ["23-24", "24-25", "25-26"]
uploaded_raw: dict[str, pd.DataFrame] = {}
mappings: dict[str, dict[str, str | None]] = {}
 
for fy in YEAR_SLOTS:
    uploaded = st.sidebar.file_uploader(
        f"FY 20{fy} CSV", type=["csv"], key=f"uploader_{fy}"
    )
    if uploaded is not None:
        file_bytes = uploaded.getvalue()
        try:
            raw = _read_csv_cached(file_bytes, uploaded.name)
        except Exception as exc:  # pragma: no cover — UI feedback only
            st.sidebar.error(f"Could not read FY {fy}: {exc}")
            continue
        uploaded_raw[fy] = raw
 
# Column mapping UI (per year, since different years' CSVs may have the same
# or different headers).
if uploaded_raw:
    with st.sidebar.expander("\u2699\uFE0F Column mapping", expanded=False):
        for fy, raw in uploaded_raw.items():
            st.markdown(f"**FY 20{fy}** — {len(raw)} rows, {len(raw.columns)} cols")
            guess = data_loader.auto_detect_mapping(raw.columns)
            mapping: dict[str, str | None] = {}
            options = ["(none)"] + list(raw.columns)
            for field in CANONICAL_FIELDS:
                default = guess.get(field)
                idx = options.index(default) if default in options else 0
                choice = st.selectbox(
                    f"{field} \u2192 column",
                    options=options,
                    index=idx,
                    key=f"map_{fy}_{field}",
                )
                mapping[field] = None if choice == "(none)" else choice
            mappings[fy] = mapping
            st.divider()
 
# Build uploads dict and load.
uploads_for_loader = {
    fy: (uploaded_raw[fy], mappings.get(fy, data_loader.auto_detect_mapping(uploaded_raw[fy].columns)))
    for fy in uploaded_raw
}
load_result = data_loader.load_and_clean(uploads_for_loader) if uploads_for_loader else None
 
if load_result is None or load_result.df.empty:
    st.title("Purchase Register Analyzer")
    st.info(
        "Upload at least one fiscal-year CSV from the left sidebar to begin.\n\n"
        "Expected columns (names flexible, will be auto-detected): "
        "**Party, Bill No, Bill Date, Quality, Qty, Rate, Amount**."
    )
    st.stop()
 
st.sidebar.success(
    f"Loaded {load_result.rows_out:,} rows "
    f"({load_result.rows_dropped:,} dropped as invalid)"
)
 
df_all = load_result.df
 
# --- Filters --------------------------------------------------------------- #
st.sidebar.header("\U0001F50D Filters")
 
years_available = sorted(df_all["fiscal_year"].dropna().unique().tolist())
selected_years = st.sidebar.multiselect(
    "Fiscal year", years_available, default=years_available
)
 
parties_available = sorted(df_all["party"].dropna().unique().tolist())
selected_parties = st.sidebar.multiselect("Party", parties_available)
 
qualities_available = sorted(df_all["quality"].dropna().unique().tolist())
selected_qualities = st.sidebar.multiselect("Quality", qualities_available)
 
# Date range
min_date = df_all["bill_date"].min()
max_date = df_all["bill_date"].max()
date_from = date_to = None
if pd.notna(min_date) and pd.notna(max_date):
    picked = st.sidebar.date_input(
        "Date range",
        value=(min_date.date(), max_date.date()),
        min_value=min_date.date(),
        max_value=max_date.date(),
    )
    if isinstance(picked, tuple) and len(picked) == 2:
        date_from, date_to = picked
 
threshold = st.sidebar.number_input(
    "High-value threshold (\u20b9)",
    min_value=0,
    value=100_000,
    step=10_000,
)
 
df = analysis.filter_df(
    df_all,
    fiscal_years=selected_years or None,
    parties=selected_parties or None,
    qualities=selected_qualities or None,
    date_from=pd.Timestamp(date_from) if date_from else None,
    date_to=pd.Timestamp(date_to) if date_to else None,
)
 
 
# --------------------------------------------------------------------------- #
# Header — KPIs
# --------------------------------------------------------------------------- #
 
st.title("\U0001F4CA Purchase Register Analyzer")
st.caption(
    f"Analysing **{len(df):,}** bills across "
    f"{df['fiscal_year'].nunique()} fiscal year(s) after filters."
)
 
kpi = analysis.kpi_summary(df)
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Bills", f"{kpi['bill_count']:,}")
c2.metric("Total Qty", f"{kpi['total_qty']:,.0f}")
c3.metric("Total Amount", analysis.format_inr(kpi["total_amount"]))
c4.metric("Unique Parties", f"{kpi['unique_parties']:,}")
c5.metric("Unique Qualities", f"{kpi['unique_qualities']:,}")
 
st.divider()
 
 
# --------------------------------------------------------------------------- #
# Tabs — the five analyses
# --------------------------------------------------------------------------- #
 
tab_party, tab_quality, tab_monthly, tab_highvalue, tab_pricegap = st.tabs(
    [
        "\U0001F3EA Party-wise Totals",
        "\U0001F9F5 Quality Analysis",
        "\U0001F4C8 Monthly Trend",
        "\U0001F48E High-Value Transactions",
        "\u2696\uFE0F Price Gaps",
    ]
)
 
 
# ---- Tab 1: Party totals -------------------------------------------------- #
with tab_party:
    st.subheader("Total Purchases by Party (ranked by amount)")
    party_df = analysis.party_totals(df)
    if party_df.empty:
        st.info("No data for the current filters.")
    else:
        top_n = st.slider("Show top N parties", 5, min(100, len(party_df)), 20)
        top = party_df.head(top_n)
 
        fig = px.bar(
            top.iloc[::-1],
            x="total_amount",
            y="party",
            orientation="h",
            hover_data={"total_qty": ":,.0f", "bill_count": True, "avg_rate": ":.2f"},
            labels={"total_amount": "Total Amount (\u20b9)", "party": "Party"},
            title=f"Top {top_n} parties by total amount",
        )
        fig.update_layout(height=max(400, 22 * top_n), margin=dict(l=0, r=0, t=50, b=0))
        st.plotly_chart(fig, use_container_width=True)
 
        display = party_df.copy()
        display["total_amount"] = display["total_amount"].map(analysis.format_inr)
        display["avg_rate"] = display["avg_rate"].map(lambda v: f"{v:,.2f}")
        display["total_qty"] = display["total_qty"].map(lambda v: f"{v:,.2f}")
        st.dataframe(display, use_container_width=True, hide_index=True)
 
 
# ---- Tab 2: Quality analysis --------------------------------------------- #
with tab_quality:
    st.subheader("Analysis by Fabric Quality")
    q_df = analysis.quality_totals(df)
    if q_df.empty:
        st.info("No data for the current filters.")
    else:
        fig = px.bar(
            q_df,
            x="quality",
            y="total_amount",
            hover_data={"total_qty": ":,.0f", "avg_rate": ":.2f", "bill_count": True},
            labels={"total_amount": "Total Amount (\u20b9)", "quality": "Quality"},
            title="Total purchase amount by quality",
        )
        st.plotly_chart(fig, use_container_width=True)
 
        display = q_df.copy()
        display["total_amount"] = display["total_amount"].map(analysis.format_inr)
        display["avg_rate"] = display["avg_rate"].map(lambda v: f"{v:,.2f}")
        display["total_qty"] = display["total_qty"].map(lambda v: f"{v:,.2f}")
        st.dataframe(display, use_container_width=True, hide_index=True)
 
 
# ---- Tab 3: Monthly trend ------------------------------------------------ #
with tab_monthly:
    st.subheader("Monthly Purchase Trend")
    m_df = analysis.monthly_trend(df)
    if m_df.empty:
        st.info("No dated data for the current filters.")
    else:
        fig_amt = px.line(
            m_df,
            x="month_start",
            y="total_amount",
            color="fiscal_year",
            markers=True,
            labels={"month_start": "Month", "total_amount": "Total Amount (\u20b9)"},
            title="Amount per month",
        )
        st.plotly_chart(fig_amt, use_container_width=True)
 
        fig_qty = px.bar(
            m_df,
            x="month_start",
            y="total_qty",
            color="fiscal_year",
            labels={"month_start": "Month", "total_qty": "Total Qty"},
            title="Quantity per month",
            barmode="group",
        )
        st.plotly_chart(fig_qty, use_container_width=True)
 
        display = m_df[
            ["year_month", "fiscal_year", "total_qty", "total_amount", "bill_count"]
        ].copy()
        display["year_month"] = display["year_month"].astype(str)
        display["total_amount"] = display["total_amount"].map(analysis.format_inr)
        display["total_qty"] = display["total_qty"].map(lambda v: f"{v:,.2f}")
        st.dataframe(display, use_container_width=True, hide_index=True)
 
 
# ---- Tab 4: High-value transactions -------------------------------------- #
with tab_highvalue:
    st.subheader(f"High-Value Transactions (> {analysis.format_inr(threshold)})")
    hv_df = analysis.high_value_transactions(df, threshold=float(threshold))
    if hv_df.empty:
        st.info("No transactions above the current threshold.")
    else:
        st.caption(
            f"{len(hv_df):,} bills totalling "
            f"{analysis.format_inr(hv_df['amount'].sum())}"
        )
        display = hv_df.copy()
        display["bill_date"] = display["bill_date"].dt.strftime("%d-%b-%Y")
        display["amount"] = display["amount"].map(analysis.format_inr)
        display["rate"] = display["rate"].map(lambda v: f"{v:,.2f}" if pd.notna(v) else "")
        display["qty"] = display["qty"].map(lambda v: f"{v:,.2f}" if pd.notna(v) else "")
        st.dataframe(display, use_container_width=True, hide_index=True)
 
        st.download_button(
            "Download high-value bills as CSV",
            data=hv_df.to_csv(index=False).encode("utf-8"),
            file_name="high_value_transactions.csv",
            mime="text/csv",
        )
 
 
# ---- Tab 5: Price gaps --------------------------------------------------- #
with tab_pricegap:
    st.subheader("Price Gap / Rate Comparison by Quality")
    pg_df = analysis.price_gaps(df)
    if pg_df.empty:
        st.info("Need at least two parties per quality with valid rates to compute gaps.")
    else:
        st.markdown("**Qualities with the largest rate spread across parties**")
        display = pg_df.copy()
        for col in ("min_rate", "avg_rate", "median_rate", "max_rate"):
            display[col] = display[col].map(lambda v: f"{v:,.2f}")
        display["gap_pct"] = display["gap_pct"].map(lambda v: f"{v:.1f}%")
        st.dataframe(display, use_container_width=True, hide_index=True)
 
        st.divider()
        st.markdown("**Drill down: rates per party for a quality**")
        multi_party_qualities = pg_df.loc[pg_df["party_count"] > 1, "quality"].tolist()
        if multi_party_qualities:
            picked = st.selectbox("Quality", multi_party_qualities)
            detail = analysis.party_rates_for_quality(df, picked)
            if detail.empty:
                st.info("No rate data for this quality.")
            else:
                fig = px.bar(
                    detail,
                    x="party",
                    y="avg_rate",
                    hover_data={
                        "min_rate": ":.2f",
                        "max_rate": ":.2f",
                        "total_qty": ":,.0f",
                        "bill_count": True,
                    },
                    labels={"avg_rate": "Avg Rate (\u20b9/mtr)", "party": "Party"},
                    title=f"Avg rate per party for {picked}",
                )
                st.plotly_chart(fig, use_container_width=True)
 
                disp = detail.copy()
                for col in ("min_rate", "avg_rate", "max_rate"):
                    disp[col] = disp[col].map(lambda v: f"{v:,.2f}")
                disp["total_qty"] = disp["total_qty"].map(lambda v: f"{v:,.2f}")
                st.dataframe(disp, use_container_width=True, hide_index=True)
        else:
            st.info("No qualities have more than one party — nothing to compare.")
 
 
# --------------------------------------------------------------------------- #
# Footer — full Excel export
# --------------------------------------------------------------------------- #
 
st.divider()
st.subheader("\U0001F4E5 Export full report")
 
tables = {
    "Party Totals": analysis.party_totals(df),
    "Quality Totals": analysis.quality_totals(df),
    "Monthly Trend": analysis.monthly_trend(df).drop(columns=["month_start"], errors="ignore")
    .assign(year_month=lambda d: d["year_month"].astype(str)),
    "High-Value Bills": analysis.high_value_transactions(df, threshold=float(threshold)),
    "Price Gaps": analysis.price_gaps(df),
}
 
xlsx_bytes = _build_excel_report(tables)
st.download_button(
    "Download all analyses as Excel (.xlsx)",
    data=xlsx_bytes,
    file_name="purchase_register_report.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
)