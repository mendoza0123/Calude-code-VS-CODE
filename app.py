"""Streamlit dashboard for the purchase-register CSV analysis tool.

Run with:
    streamlit run app.py
"""

from __future__ import annotations

from pathlib import Path
from io import BytesIO

import pandas as pd
import plotly.express as px
import streamlit as st

import analysis
import data_loader
from data_loader import CANONICAL_FIELDS


# --------------------------------------------------------------------------- #
# Bundled data paths
# --------------------------------------------------------------------------- #

DATA_DIR = Path(__file__).parent / "data"
BUNDLED_FILES: dict[str, Path] = {
    "23-24": DATA_DIR / "Grey_Analysis_23-24.csv",
    "24-25": DATA_DIR / "Grey_Analysis_24-25.csv",
    "25-26": DATA_DIR / "Grey_Analysis_25-26.csv",
}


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


@st.cache_data(show_spinner=False)
def _load_bundled() -> dict[str, pd.DataFrame]:
    """Load the bundled CSV files from the data/ folder."""
    result: dict[str, pd.DataFrame] = {}
    for fy, path in BUNDLED_FILES.items():
        if path.exists():
            result[fy] = pd.read_csv(path, dtype=str)
    return result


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
# Drill-down modals
# --------------------------------------------------------------------------- #

@st.dialog("Party Detail", width="large")
def show_party_dialog(df: pd.DataFrame, party: str) -> None:
    """Modal: full transaction history for one supplier."""
    ledger = analysis.party_ledger(df, party)
    st.markdown(f"### \U0001f4cb {party} — Full History")
    if ledger.empty:
        st.warning(f"No data for **{party}** under the current filters.")
        return
    total_qty = ledger["qty"].sum()
    total_amount = ledger["amount"].sum()
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Total Bills",       f"{len(ledger):,}")
    k2.metric("Total Qty (mtrs)",  f"{total_qty:,.0f}")
    k3.metric("Total Amount",      analysis.format_inr(total_amount))
    k4.metric("Weighted Avg Rate", f"\u20b9{(total_amount / total_qty if total_qty else 0):,.2f}")
    # Annual spend bar
    yearly = (
        ledger.groupby("fiscal_year", dropna=True)
        .agg(total_amount=("amount", "sum"))
        .reset_index()
        .sort_values("fiscal_year")
    )
    st.plotly_chart(
        px.bar(yearly, x="fiscal_year", y="total_amount", text_auto=".3s",
               title=f"Annual spend — {party}",
               labels={"fiscal_year": "FY", "total_amount": "Amount (\u20b9)"}),
        use_container_width=True, key=f"dlg_pa_{party}",
    )
    # Quality breakdown bar
    qb = (
        ledger.groupby("quality", dropna=True)["amount"]
        .sum().sort_values(ascending=False).reset_index()
    )
    st.plotly_chart(
        px.bar(qb, x="quality", y="amount",
               title=f"Quality breakdown — {party}",
               labels={"quality": "Quality", "amount": "Amount (\u20b9)"}),
        use_container_width=True, key=f"dlg_pq_{party}",
    )
    # Transaction table
    st.markdown("**All transactions**")
    disp = ledger.copy()
    disp["bill_date"] = disp["bill_date"].dt.strftime("%d-%b-%Y")
    disp["amount"] = disp["amount"].map(analysis.format_inr)
    disp["rate"]   = disp["rate"].map(lambda v: f"{v:,.2f}" if pd.notna(v) else "")
    disp["qty"]    = disp["qty"].map(lambda v: f"{v:,.2f}" if pd.notna(v) else "")
    st.dataframe(disp, use_container_width=True, hide_index=True, height=300)
    safe = party.replace(" ", "_").replace("/", "-")
    st.download_button(
        "\u2b07 Download CSV",
        data=ledger.to_csv(index=False).encode("utf-8"),
        file_name=f"ledger_{safe}.csv",
        mime="text/csv",
        key=f"dlg_pdl_{party}",
    )


@st.dialog("Quality Profile", width="large")
def show_quality_dialog(df: pd.DataFrame, quality: str) -> None:
    """Modal: rate profile and transaction history for one fabric quality."""
    st.markdown(f"### \U0001f9f5 {quality} — Quality Profile")
    q_df = df.loc[df["quality"] == quality]
    if q_df.empty:
        st.warning(f"No data for **{quality}** under the current filters.")
        return
    total_qty = q_df["qty"].sum(skipna=True)
    total_amount = q_df["amount"].sum(skipna=True)
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Total Bills",      f"{len(q_df):,}")
    k2.metric("Total Qty (mtrs)", f"{total_qty:,.0f}")
    k3.metric("Total Amount",     analysis.format_inr(total_amount))
    k4.metric("Avg Rate",         f"\u20b9{(total_amount / total_qty if total_qty else 0):,.2f}")
    # Supplier comparison bar (cheapest to costliest)
    pr = analysis.party_rates_for_quality(df, quality)
    if not pr.empty:
        st.plotly_chart(
            px.bar(pr, x="party", y="avg_rate",
                   hover_data={"min_rate": ":.2f", "max_rate": ":.2f",
                               "total_qty": ":,.0f", "bill_count": True},
                   title=f"Rate by supplier — {quality}",
                   labels={"avg_rate": "Avg Rate (\u20b9/mtr)", "party": "Party"}),
            use_container_width=True, key=f"dlg_qp_{quality}",
        )
    # Rate trend line
    rt = analysis.quality_rate_trend(df)
    qt = rt.loc[rt["quality"] == quality]
    if not qt.empty:
        st.plotly_chart(
            px.line(qt, x="month_start", y="avg_rate", markers=True,
                    hover_data={"total_qty": ":,.0f", "bill_count": True, "fiscal_year": True},
                    title=f"Rate trend — {quality}",
                    labels={"month_start": "Month", "avg_rate": "Avg Rate (\u20b9/mtr)"}),
            use_container_width=True, key=f"dlg_qt_{quality}",
        )
    # Transaction table
    st.markdown("**All transactions**")
    disp = q_df.sort_values(["bill_date", "bill_no"], ascending=[False, False]).copy()
    disp["bill_date"] = disp["bill_date"].dt.strftime("%d-%b-%Y")
    disp["amount"] = disp["amount"].map(analysis.format_inr)
    disp["rate"]   = disp["rate"].map(lambda v: f"{v:,.2f}" if pd.notna(v) else "")
    disp["qty"]    = disp["qty"].map(lambda v: f"{v:,.2f}" if pd.notna(v) else "")
    display_cols = [c for c in
                    ["fiscal_year", "bill_date", "bill_no", "party", "quality", "qty", "rate", "amount"]
                    if c in disp.columns]
    st.dataframe(disp[display_cols], use_container_width=True, hide_index=True, height=300)
    safe = quality.replace(" ", "_").replace("/", "-")
    dl_df = q_df.sort_values(["bill_date", "bill_no"], ascending=[False, False])
    st.download_button(
        "\u2b07 Download CSV",
        data=dl_df.to_csv(index=False).encode("utf-8"),
        file_name=f"quality_{safe}.csv",
        mime="text/csv",
        key=f"dlg_qdl_{quality}",
    )


# --------------------------------------------------------------------------- #
# Sidebar — data source, uploads, column mapping, filters
# --------------------------------------------------------------------------- #

st.sidebar.title("\U0001F4C2 Data")

YEAR_SLOTS = ["23-24", "24-25", "25-26"]

# Load bundled data first; users can optionally override with their own files.
bundled = _load_bundled()
uploaded_raw: dict[str, pd.DataFrame] = dict(bundled)  # start with bundled
mappings: dict[str, dict[str, str | None]] = {}

with st.sidebar.expander("\U0001F4E4 Replace / add CSV files", expanded=False):
    st.caption("Bundled data is pre-loaded. Upload a file below to override a year.")
    for fy in YEAR_SLOTS:
        label = f"FY 20{fy} CSV"
        if fy in bundled:
            label += " (bundled \u2714)"
        uploaded = st.file_uploader(label, type=["csv"], key=f"uploader_{fy}")
        if uploaded is not None:
            file_bytes = uploaded.getvalue()
            try:
                uploaded_raw[fy] = _read_csv_cached(file_bytes, uploaded.name)
                st.success(f"FY {fy} replaced with uploaded file.")
            except Exception as exc:
                st.error(f"Could not read FY {fy}: {exc}")

# Column mapping UI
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
        "No data found. Place CSV files in the `data/` folder or upload them "
        "using the sidebar.\n\n"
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
 
(
    tab_party, tab_quality, tab_monthly, tab_highvalue, tab_pricegap,
    tab_rate_trend, tab_ledger, tab_yoy, tab_concentration,
) = st.tabs(
    [
        "\U0001F3EA Party Totals",
        "\U0001F9F5 Quality Analysis",
        "\U0001F4C8 Monthly Trend",
        "\U0001F48E High-Value Bills",
        "\u2696\uFE0F Price Gaps",
        "\U0001F4C9 Rate Trend",
        "\U0001F4CB Party Ledger",
        "\U0001F4CA Year-on-Year",
        "\U0001F967 Supplier Risk",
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
        ev_pt = st.plotly_chart(fig, use_container_width=True,
                                on_select="rerun", key="party_totals_bar")
        _pts = ev_pt.selection.points if ev_pt and ev_pt.selection else []
        if _pts:
            _clicked = _pts[0].get("y")  # horizontal bar → y = party name
            if _clicked:
                show_party_dialog(df, _clicked)
 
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
        ev_qa = st.plotly_chart(fig, use_container_width=True,
                                on_select="rerun", key="quality_analysis_bar")
        _pts = ev_qa.selection.points if ev_qa and ev_qa.selection else []
        if _pts:
            _clicked = _pts[0].get("x")  # vertical bar → x = quality name
            if _clicked:
                show_quality_dialog(df, _clicked)
 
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
                ev_pg = st.plotly_chart(fig, use_container_width=True,
                                        on_select="rerun", key="pricegap_party_bar")
                _pts = ev_pg.selection.points if ev_pg and ev_pg.selection else []
                if _pts:
                    _clicked = _pts[0].get("x")  # vertical bar → x = party name
                    if _clicked:
                        show_party_dialog(df, _clicked)
 
                disp = detail.copy()
                for col in ("min_rate", "avg_rate", "max_rate"):
                    disp[col] = disp[col].map(lambda v: f"{v:,.2f}")
                disp["total_qty"] = disp["total_qty"].map(lambda v: f"{v:,.2f}")
                st.dataframe(disp, use_container_width=True, hide_index=True)
        else:
            st.info("No qualities have more than one party — nothing to compare.")
 
 


# ---- Tab 6: Quality rate trend ------------------------------------------- #
with tab_rate_trend:
    st.subheader("Quality Rate Trend over Time")
    rt_df = analysis.quality_rate_trend(df)
    if rt_df.empty:
        st.info("No dated rate data for the current filters.")
    else:
        all_qualities = sorted(rt_df["quality"].unique().tolist())
        top5 = (
            df.groupby("quality")["amount"].sum()
            .sort_values(ascending=False)
            .head(5)
            .index.tolist()
        )
        selected_q = st.multiselect(
            "Qualities to plot", all_qualities,
            default=[q for q in top5 if q in all_qualities],
            key="rt_quality_pick",
        )
        if not selected_q:
            st.info("Select at least one quality above.")
        else:
            plot_df = rt_df.loc[rt_df["quality"].isin(selected_q)]
            fig = px.line(
                plot_df,
                x="month_start",
                y="avg_rate",
                color="quality",
                markers=True,
                labels={"month_start": "Month", "avg_rate": "Avg Rate (₹/mtr)", "quality": "Quality"},
                title="Monthly average rate per fabric quality",
                hover_data={"total_qty": ":,.0f", "bill_count": True, "fiscal_year": True},
            )
            fig.update_layout(hovermode="x unified")
            ev_rt = st.plotly_chart(fig, use_container_width=True,
                                    on_select="rerun", key="rate_trend_line")
            _pts = ev_rt.selection.points if ev_rt and ev_rt.selection else []
            if _pts:
                pt = _pts[0]
                # px.line(color="quality") sets legendgroup to the quality name
                _clicked = pt.get("legendgroup")
                if not _clicked:
                    cn = pt.get("curveNumber")
                    if cn is not None and cn < len(selected_q):
                        _clicked = selected_q[cn]
                if _clicked:
                    show_quality_dialog(df, _clicked)

            disp = plot_df[["quality", "year_month", "fiscal_year", "avg_rate", "total_qty", "bill_count"]].copy()
            disp["year_month"] = disp["year_month"].astype(str)
            disp["avg_rate"] = disp["avg_rate"].map(lambda v: f"{v:,.2f}")
            disp["total_qty"] = disp["total_qty"].map(lambda v: f"{v:,.0f}")
            st.dataframe(disp, use_container_width=True, hide_index=True)


# ---- Tab 7: Party ledger ------------------------------------------------- #
with tab_ledger:
    st.subheader("Party Ledger")
    all_parties = sorted(df["party"].dropna().unique().tolist())
    if not all_parties:
        st.info("No party data available.")
    else:
        chosen_party = st.selectbox("Select a party", all_parties, key="ledger_party")
        ledger = analysis.party_ledger(df, chosen_party)
        if ledger.empty:
            st.info("No bills found for this party.")
        else:
            total_amt = ledger["amount"].sum()
            total_qty = ledger["qty"].sum()
            lc1, lc2, lc3, lc4 = st.columns(4)
            lc1.metric("Bills", f"{len(ledger):,}")
            lc2.metric("Total Qty", f"{total_qty:,.0f}")
            lc3.metric("Total Amount", analysis.format_inr(total_amt))
            lc4.metric("Avg Rate", f"{(total_amt/total_qty if total_qty else 0):,.2f}")

            yearly = (
                ledger.groupby("fiscal_year")
                .agg(total_amount=("amount", "sum"), total_qty=("qty", "sum"), bills=("amount", "size"))
                .reset_index()
            )
            fig_y = px.bar(
                yearly, x="fiscal_year", y="total_amount",
                text_auto=".3s",
                labels={"fiscal_year": "Fiscal Year", "total_amount": "Amount (₹)"},
                title=f"Annual spend — {chosen_party}",
            )
            st.plotly_chart(fig_y, use_container_width=True)

            st.markdown("**All bills**")
            disp = ledger.copy()
            disp["bill_date"] = disp["bill_date"].dt.strftime("%d-%b-%Y")
            disp["amount"] = disp["amount"].map(analysis.format_inr)
            disp["rate"] = disp["rate"].map(lambda v: f"{v:,.2f}" if pd.notna(v) else "")
            disp["qty"] = disp["qty"].map(lambda v: f"{v:,.2f}" if pd.notna(v) else "")
            st.dataframe(disp, use_container_width=True, hide_index=True)

            st.download_button(
                f"Download {chosen_party} ledger as CSV",
                data=ledger.to_csv(index=False).encode("utf-8"),
                file_name=f"ledger_{chosen_party.replace(' ', '_')}.csv",
                mime="text/csv",
                key="ledger_download",
            )


# ---- Tab 8: Year-on-Year comparison -------------------------------------- #
with tab_yoy:
    st.subheader("Year-on-Year Comparison")
    yoy = analysis.yoy_comparison(df)
    if yoy.empty:
        st.info("Need data from at least one fiscal year.")
    else:
        col_a, col_b = st.columns(2)
        with col_a:
            fig_amt = px.bar(
                yoy, x="fiscal_year", y="total_amount",
                text_auto=".3s",
                labels={"fiscal_year": "FY", "total_amount": "Total Amount (₹)"},
                title="Total spend by fiscal year",
            )
            st.plotly_chart(fig_amt, use_container_width=True)
        with col_b:
            fig_qty = px.bar(
                yoy, x="fiscal_year", y="total_qty",
                text_auto=".3s",
                labels={"fiscal_year": "FY", "total_qty": "Total Qty (mtrs)"},
                title="Total quantity by fiscal year",
            )
            st.plotly_chart(fig_qty, use_container_width=True)

        fig_rate = px.line(
            yoy, x="fiscal_year", y="weighted_avg_rate",
            markers=True,
            labels={"fiscal_year": "FY", "weighted_avg_rate": "Weighted Avg Rate (₹/mtr)"},
            title="Weighted average rate trend",
        )
        st.plotly_chart(fig_rate, use_container_width=True)

        disp = yoy.copy()
        disp["total_amount"] = disp["total_amount"].map(analysis.format_inr)
        disp["total_qty"] = disp["total_qty"].map(lambda v: f"{v:,.0f}")
        disp["weighted_avg_rate"] = disp["weighted_avg_rate"].map(lambda v: f"{v:,.2f}")
        disp["amount_growth_pct"] = disp["amount_growth_pct"].map(
            lambda v: f"{v:+.1f}%" if pd.notna(v) else "—"
        )
        disp["qty_growth_pct"] = disp["qty_growth_pct"].map(
            lambda v: f"{v:+.1f}%" if pd.notna(v) else "—"
        )
        st.dataframe(disp, use_container_width=True, hide_index=True)


# ---- Tab 9: Supplier concentration risk ---------------------------------- #
with tab_concentration:
    st.subheader("Supplier Concentration Risk")
    pareto = analysis.pareto_parties(df)
    summary = analysis.pareto_summary(df)
    if pareto.empty:
        st.info("No party data available.")
    else:
        pk1, pk2, pk3 = st.columns(3)
        pk1.metric("Parties driving 50% spend", summary["parties_for_50pct"])
        pk2.metric("Parties driving 80% spend", summary["parties_for_80pct"])
        pk3.metric("Parties driving 90% spend", summary["parties_for_90pct"])

        top_n_conc = st.slider(
            "Show top N suppliers in pie chart", 5, min(20, len(pareto)), 10, key="conc_slider"
        )
        top_pareto = pareto.head(top_n_conc).copy()
        others_amt = pareto.iloc[top_n_conc:]["total_amount"].sum()
        if others_amt > 0:
            total_spend = pareto["total_amount"].sum()
            others_row = pd.DataFrame([{
                "party": f"Others ({len(pareto) - top_n_conc})",
                "total_amount": others_amt,
                "share_pct": others_amt / total_spend * 100 if total_spend else 0,
                "cum_share_pct": 100.0,
                "rank": top_n_conc + 1,
            }])
            pie_df = pd.concat([top_pareto, others_row], ignore_index=True)
        else:
            pie_df = top_pareto

        col_pie, col_curve = st.columns(2)
        with col_pie:
            fig_pie = px.pie(
                pie_df, names="party", values="total_amount",
                title=f"Spend share — top {top_n_conc} parties",
                hole=0.35,
            )
            fig_pie.update_traces(textposition="inside", textinfo="percent+label")
            ev_pie = st.plotly_chart(fig_pie, use_container_width=True,
                                     on_select="rerun", key="supplier_risk_pie")
            _pts = ev_pie.selection.points if ev_pie and ev_pie.selection else []
            if _pts:
                _label = _pts[0].get("label", "")
                # Skip the aggregated "Others (N)" bucket
                if _label and not _label.startswith("Others ("):
                    show_party_dialog(df, _label)

        with col_curve:
            fig_curve = px.line(
                pareto, x="rank", y="cum_share_pct",
                labels={"rank": "# Suppliers (ranked by spend)", "cum_share_pct": "Cumulative spend %"},
                title="Pareto curve",
            )
            fig_curve.add_hline(
                y=80, line_dash="dash", line_color="red",
                annotation_text="80%", annotation_position="bottom right",
            )
            fig_curve.update_layout(yaxis_range=[0, 100])
            st.plotly_chart(fig_curve, use_container_width=True)

        disp = pareto.copy()
        disp["total_amount"] = disp["total_amount"].map(analysis.format_inr)
        disp["share_pct"] = disp["share_pct"].map(lambda v: f"{v:.1f}%")
        disp["cum_share_pct"] = disp["cum_share_pct"].map(lambda v: f"{v:.1f}%")
        st.dataframe(disp, use_container_width=True, hide_index=True)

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
    "Rate Trend": analysis.quality_rate_trend(df)
    .drop(columns=["month_start"], errors="ignore")
    .assign(year_month=lambda d: d["year_month"].astype(str)),
    "Year-on-Year": analysis.yoy_comparison(df),
    "Supplier Risk": analysis.pareto_parties(df),
}
 
xlsx_bytes = _build_excel_report(tables)
st.download_button(
    "Download all analyses as Excel (.xlsx)",
    data=xlsx_bytes,
    file_name="purchase_register_report.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
)